# Aegis Python client

Install with `pip install requests`, then:

```python
from aegis import AegisClient

client = AegisClient("http://127.0.0.1:8000", token="aeg_...")
workspaces = client.list_workspaces()
usage = client.get_usage(workspaces[0]["id"])
```

The client uses bearer tokens from the Aegis API tokens page.