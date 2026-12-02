"""Local stdio MCP bridge. Never print ordinary logs to stdout."""
import json
from pathlib import Path
from mcp.server.fastmcp import FastMCP
from sdk.staged_client import StagedWorkflowClient
from controller import WorkflowController

ticket = json.loads(Path('/app/.opaqra_lab/staged_workflow_ticket.json').read_text())
controller = WorkflowController(StagedWorkflowClient(ticket), float(ticket['payload']['expires_at']))
mcp = FastMCP('OPAQRA')

@mcp.tool()
def request_hr_reference() -> dict:
    """Initialize the locally administrator-approved synthetic Engineering bonus workflow."""
    return controller.run('START')

@mcp.tool()
def identify_eligible_employees(reference: str) -> dict:
    """Consume the current HR reference and return the fresh Payroll reference."""
    return controller.run('HR', reference)

@mcp.tool()
def calculate_protected_bonuses(reference: str) -> dict:
    """Consume the Payroll reference to calculate the approved 10 percent bonuses internally."""
    return controller.run('PAYROLL', reference)

@mcp.tool()
def prepare_protected_notifications(reference: str) -> dict:
    """Consume the final reference and prepare confidential notifications; do not send email."""
    return controller.run('NOTIFICATION', reference)

if __name__ == '__main__':
    mcp.run(transport='stdio')
