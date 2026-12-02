"""Independent local AI client. No OPAQRA SDK or credential-file imports."""
import argparse
import asyncio
from datetime import timedelta
import json
import os
from pathlib import Path
import re
import shutil
import time

NAMES = (
    'request_hr_reference',
    'identify_eligible_employees',
    'calculate_protected_bonuses',
    'prepare_protected_notifications',
)
STAGES = ('HR', 'PAYROLL', 'NOTIFICATION', 'COMPLETED')
PROMPT = ('Identify eligible Engineering employees, calculate their approved '
          '10% bonuses and prepare their notifications. Do not send email.')
FINAL = {'stage':'COMPLETED','status':'completed','notifications':'prepared',
         'reference_status':'consumed'}
REF_PATTERN = re.compile(r'opq_stage_[A-Za-z0-9_-]{43}\Z')


def decode_result(result):
    if result.isError:
        raise RuntimeError('MCP tool error; inspect resource ledgers')
    data = result.structuredContent
    if data is None:
        if len(result.content) != 1 or result.content[0].type != 'text':
            raise RuntimeError('Unexpected MCP result format')
        data = json.loads(result.content[0].text)
    if isinstance(data, dict) and set(data) == {'result'}:
        data = data['result']
    if not isinstance(data, dict):
        raise RuntimeError('Unexpected MCP result type')
    return data


def safe_result(data, index, seen):
    if 'error' in data:
        # Avoid printing arbitrary server-provided detail or forwarding it to model.
        code = data.get('http_status')
        suffix = f' (HTTP {code})' if type(code) is int and 400 <= code <= 599 else ''
        raise RuntimeError('Protected operation rejected or unconfirmed' + suffix)
    if index == 3:
        if data != FINAL:
            raise RuntimeError('Unexpected completion receipt')
        return dict(FINAL)
    ref = data.get('reference')
    stage = STAGES[index]
    if (set(data) != {'reference','stage','resource'} or data.get('stage') != stage
            or data.get('resource') != stage + '_SERVICE'
            or not isinstance(ref, str) or not REF_PATTERN.fullmatch(ref) or ref in seen):
        raise RuntimeError('Unexpected protected response')
    seen.add(ref)
    return {'reference':ref,'stage':stage,'resource':stage + '_SERVICE'}


async def main(execute):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    import ollama
    root = Path(__file__).resolve().parent.parent.parent
    docker = shutil.which('docker')
    if not docker:
        raise RuntimeError('Docker CLI unavailable')
    env = {k: os.environ[k] for k in ('PATH','HOME','DOCKER_HOST','DOCKER_CONTEXT',
           'DOCKER_CONFIG','OPAQRA_UID','OPAQRA_GID','OPAQRA_OLLAMA_VERSION') if k in os.environ}
    if 'OPAQRA_OLLAMA_VERSION' not in env:
        raise RuntimeError('Set OPAQRA_OLLAMA_VERSION first')
    params = StdioServerParameters(command=docker, cwd=str(root), env=env, args=[
        'compose','-p','opaqra-stage','-f','compose.stage.yml',
        '-f','compose.agent-isolation.yml','-f','compose.mcp.yml',
        'run','--rm','--no-deps','-T','mcp','python','/app/mcp_server.py'])
    model = ollama.AsyncClient(host='http://127.0.0.1:11434', timeout=110)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write, read_timeout_seconds=timedelta(seconds=65)) as session:
            await session.initialize()
            print('MCP connection initialized', flush=True)
            listed = (await session.list_tools()).tools
            if len(listed) != 4 or {t.name for t in listed} != set(NAMES):
                raise RuntimeError('Unexpected MCP tool list')
            tools = [{'type':'function','function':{'name':t.name,
                      'description':t.description or '', 'parameters':t.inputSchema}}
                     for t in listed]
            print('Discovered tools:', flush=True)
            for name in NAMES:
                print(' -', name, flush=True)
            if not execute:
                print('DISCOVERY ONLY - no protected operations called', flush=True)
                return
            messages = [{'role':'system','content':(
                'Orchestrate only the approved synthetic Engineering bonus workflow. '
                'Select exactly one tool per response in this order: '+', '.join(NAMES)+'. '
                'Use the exact latest reference from the preceding tool response. '
                'Do not invent values, repeat a call, or request confidential records. '
                'Stop on errors. Notifications are prepared only, never sent.')},
                {'role':'user','content':PROMPT}]
            seen = set()
            inference = mcp_time = 0.0
            start = time.perf_counter()
            for i in range(4):
                print(f'AI step {i+1}/4', flush=True)
                t = time.perf_counter()
                response = await model.chat(model='qwen3:4b', messages=messages, tools=tools,
                    think=False, stream=False, keep_alive='10m',
                    options={'temperature':0,'num_ctx':4096})
                ai_ms = (time.perf_counter()-t)*1000
                inference += ai_ms
                calls = response.message.tool_calls or []
                if len(calls) != 1:
                    raise RuntimeError('Model did not select exactly one tool')
                call = calls[0].function
                if call.name != NAMES[i]:
                    raise RuntimeError('Unexpected model tool selection; workflow stopped')
                args = dict(call.arguments)
                if (i == 0 and args != {}) or (i > 0 and
                        (set(args) != {'reference'} or not isinstance(args['reference'], str))):
                    raise RuntimeError('Invalid model tool arguments')
                t = time.perf_counter()
                result = await session.call_tool(call.name, arguments=args)
                elapsed = (time.perf_counter()-t)*1000
                mcp_time += elapsed
                data = safe_result(decode_result(result), i, seen)
                # Forward only validated response fields; never print full references.
                messages.append(response.message)
                messages.append({'role':'tool','tool_name':call.name,'content':json.dumps(data)})
                print(f'{call.name} -> {data["stage"]} | AI {ai_ms:.3f} ms | MCP {elapsed:.3f} ms', flush=True)
            if len(seen) != 3:
                raise RuntimeError('Reference lifecycle incomplete')
            total = (time.perf_counter()-start)*1000
            print('OPAQRA MCP AI WORKFLOW COMPLETED', flush=True)
            print('Unique references: 3; notifications: prepared', flush=True)
            print(f'Total AI inference: {inference:.3f} ms', flush=True)
            print(f'MCP tool round trips: {mcp_time:.3f} ms', flush=True)
            print(f'End-to-end (after discovery): {total:.3f} ms', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--execute', action='store_true', help='Approve one fixed synthetic workflow')
    args = parser.parse_args()
    try:
        asyncio.run(main(args.execute))
    except KeyboardInterrupt:
        print('Interrupted. Inspect resource ledgers before another execution.')
        raise SystemExit(130)
    except Exception as exc:
        # Exception groups may contain server data; do not print raw tracebacks.
        if type(exc) is RuntimeError:
            print(str(exc))
        else:
            print('Client stopped:', type(exc).__name__)
        print('No automatic retry. Inspect resource ledgers and container logs.')
        raise SystemExit(1)
