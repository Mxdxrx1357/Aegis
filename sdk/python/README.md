# Aegis Python client

Install with Python 3.10+. The client uses only the standard library.

```python
from aegis import AegisClient

client = AegisClient("http://127.0.0.1:8000", token="aeg_...")
workspaces = client.list_workspaces()
workspace = client.create_workspace({"name": "Desk"})
usage = client.get_usage(workspace["id"])
```

## Main methods

- `list_workspaces()`, `create_workspace(payload)`
- `list_instruments()`
- `list_backtests(workspace_id)`, `get_backtest(workspace_id, run_id)`, `submit_backtest(workspace_id, payload)`
- `submit_portfolio_backtest(workspace_id, payload)`, `submit_sweep(workspace_id, payload)`
- `list_paper_accounts(workspace_id)`, `create_paper_account(workspace_id, payload)`, `place_paper_order(workspace_id, account_id, payload)`
- `list_alerts(workspace_id)`, `list_audit_events(workspace_id)`, `export_audit(workspace_id, format)`
- `list_strategy_templates()`, `clone_strategy_from_template(workspace_id, template_id, name)`
- `get_notification_settings(workspace_id)`, `get_usage(workspace_id)`
- `get_sso_settings(workspace_id)`, `update_sso_settings(workspace_id, payload)`
- `request(method, path, payload)` for any endpoint

Use bearer tokens from the Aegis API tokens page.