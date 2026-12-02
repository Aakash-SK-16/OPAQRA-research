"""Real MCP stdio client test; --execute explicitly enables one synthetic workflow."""
import asyncio
import json
import sys
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

NAMES = ['request_hr_reference','identify_eligible_employees','calculate_protected_bonuses','prepare_protected_notifications']

async def main():
    params = StdioServerParameters(command=sys.executable, args=['/app/mcp_server.py'])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            print('PASS - MCP initialized')
            tools = await session.list_tools()
            assert {t.name for t in tools.tools} == set(NAMES)
            print('PASS - Exactly four protected tools discovered')
            async def call(name, arguments):
                result = await session.call_tool(name, arguments=arguments)
                assert not result.isError, 'MCP tool error (inspect service state)'
                data = result.structuredContent
                if data is None:
                    data = json.loads(result.content[0].text)
                # FastMCP versions may wrap an unstructured dict result.
                if set(data) == {'result'} and isinstance(data['result'], dict):
                    data = data['result']
                assert isinstance(data, dict)
                return data
            result = await call(NAMES[2], {'reference':'invalid'})
            assert result == {'error':'INVALID_TRANSITION'}
            print('PASS - Out-of-order call rejected')
            if '--execute' not in sys.argv:
                print('DISCOVERY TEST PASSED - no resource operations performed')
                return
            refs = []
            for i,name in enumerate(NAMES):
                args = {} if i == 0 else {'reference':refs[-1]}
                result = await call(name,args)
                if 'error' in result:
                    raise RuntimeError('Protected call failed: '+str(result.get('error'))+' HTTP '+str(result.get('http_status','—')))
                if i < 3:
                    assert set(result) == {'stage','resource','reference'}
                    assert result['stage'] == ['HR','PAYROLL','NOTIFICATION'][i]
                    assert result['reference'] not in refs
                    refs.append(result['reference'])
                    if i == 0:
                        bad = await call(NAMES[1], {'reference':'incorrect'})
                        assert bad == {'error':'INCORRECT_REFERENCE'}
                        print('PASS - Incorrect reference rejected')
                else:
                    assert result == {'stage':'COMPLETED','status':'completed','notifications':'prepared','reference_status':'consumed'}
                print('PASS - '+name+' -> '+result['stage'])
            assert len(set(refs)) == 3
            replay = await call(NAMES[-1],{'reference':refs[-1]})
            assert replay == {'error':'INVALID_TRANSITION'}
            print('PASS - Completed session rejects replay')
            print('MCP WORKFLOW COMPLETED - 3 unique references; no confidential records returned')

if __name__ == '__main__':
    asyncio.run(main())
