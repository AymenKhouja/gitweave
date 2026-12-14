# GitWeave Utils Module

**Utility functions and decorators for GitWeave.**

The `gitweave.utils` module provides utility functions used across the GitWeave library, including retry logic for network resilience.

## Module Structure

```
utils/
├── __init__.py    # Module exports
└── retry.py       # Retry decorator with exponential backoff
```

## Quick Reference

### Classes and Functions

| Name | Description |
|------|-------------|
| `retry_on_network_error` | Decorator for retrying on network errors |
| `RetryConfig` | Configuration for retry behavior |
| `DEFAULT_NETWORK_EXCEPTIONS` | Default exceptions to retry on |

## Retry Utilities

### retry_on_network_error Decorator

The `retry_on_network_error` decorator implements automatic retry with exponential backoff for operations that may fail due to transient network errors.

#### Basic Usage

```python
from gitweave.utils import retry_on_network_error

@retry_on_network_error()
def fetch_remote_data() -> dict:
    """Fetch data from a remote API."""
    return requests.get("https://api.example.com/data").json()
```

#### With Custom Configuration

```python
@retry_on_network_error(
    max_attempts=5,      # Try up to 5 times
    delay=2.0,           # Start with 2 second delay
    backoff=3.0,         # Triple delay each retry
)
def unreliable_operation() -> str:
    """Operation that might fail transiently."""
    return perform_network_call()
```

#### Custom Exceptions

```python
from git.exc import GitCommandError

@retry_on_network_error(
    max_attempts=3,
    exceptions=(ConnectionError, TimeoutError, GitCommandError),
)
def git_push() -> None:
    """Push with retry on git network errors."""
    subprocess.run(["git", "push"], check=True)
```

### Configuration Parameters

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `max_attempts` | `int` | 3 | Maximum retry attempts (must be >= 1) |
| `delay` | `float` | 1.0 | Initial delay in seconds (must be >= 0) |
| `backoff` | `float` | 2.0 | Delay multiplier per retry (must be >= 1) |
| `exceptions` | `tuple` | `DEFAULT_NETWORK_EXCEPTIONS` | Exception types to retry on |

### Default Retry Exceptions

The `DEFAULT_NETWORK_EXCEPTIONS` tuple includes:

```python
DEFAULT_NETWORK_EXCEPTIONS = (
    ConnectionError,  # Network connection failures
    TimeoutError,     # Network timeouts
    OSError,          # Low-level network errors
)
```

### Retry Sequence Example

With `max_attempts=4`, `delay=1.0`, `backoff=2.0`:

```
Attempt 1 -> fails -> wait 1.0 seconds
Attempt 2 -> fails -> wait 2.0 seconds
Attempt 3 -> fails -> wait 4.0 seconds
Attempt 4 -> fails -> raise exception
```

Total wait time: 7 seconds before final failure.

### RetryConfig Class

For programmatic configuration:

```python
from gitweave.utils.retry import RetryConfig

config = RetryConfig(
    max_attempts=5,
    delay=0.5,
    backoff=3.0,
    exceptions=(ConnectionError, TimeoutError),
)

print(config.max_attempts)  # 5
print(config.delay)         # 0.5
print(config.backoff)       # 3.0
```

### Logging

The decorator logs retry attempts:

- **DEBUG**: Each retry attempt with delay information
- **WARNING**: When max attempts exceeded (final failure)

```python
import logging
logging.basicConfig(level=logging.DEBUG)

# Now retry attempts will be logged:
# DEBUG: Attempt 1/3 for fetch_data failed with ConnectionError: ...
#        Retrying in 1.00 seconds...
```

## Usage in GitWeave

The retry decorator is used internally for network-sensitive operations:

### Git Remote Operations

```python
# In gitweave/git/operations.py

@retry_on_network_error(
    max_attempts=3,
    delay=1.0,
    backoff=2.0,
    exceptions=(ConnectionError, TimeoutError, OSError, GitCommandError),
)
def _do_push() -> None:
    remote_obj.push()
```

### GitHub API Calls

```python
# In gitweave/providers/github/operations.py

@retry_on_network_error()
def _call_gh_api() -> dict:
    return subprocess.run(["gh", "api", endpoint], ...)
```

## Error Handling

The decorator re-raises the last exception if all attempts fail:

```python
from gitweave.utils import retry_on_network_error

@retry_on_network_error(max_attempts=3)
def flaky_operation() -> str:
    raise ConnectionError("Network unavailable")

try:
    flaky_operation()
except ConnectionError as e:
    # After 3 failed attempts, the ConnectionError is raised
    print(f"All retries failed: {e}")
```

## Best Practices

### 1. Choose Appropriate Max Attempts

```python
# For quick operations with fast recovery
@retry_on_network_error(max_attempts=3, delay=0.5)

# For critical operations needing more attempts
@retry_on_network_error(max_attempts=5, delay=1.0)
```

### 2. Balance Delay and Backoff

```python
# Fast retries for quick transient errors
@retry_on_network_error(delay=0.1, backoff=2.0)

# Slower retries for rate-limited APIs
@retry_on_network_error(delay=5.0, backoff=1.5)
```

### 3. Be Specific About Exceptions

```python
# Only retry on known transient errors
@retry_on_network_error(
    exceptions=(ConnectionError, TimeoutError),  # Not OSError
)
def specific_operation():
    ...

# Include library-specific exceptions
@retry_on_network_error(
    exceptions=(ConnectionError, TimeoutError, requests.RequestException),
)
def requests_operation():
    ...
```

### 4. Consider Total Time

Calculate maximum wait time before choosing parameters:

```python
# max_attempts=3, delay=1, backoff=2
# Total wait: 1 + 2 = 3 seconds (plus operation time)

# max_attempts=5, delay=2, backoff=2
# Total wait: 2 + 4 + 8 + 16 = 30 seconds!
```

## Type Safety

The decorator preserves function signatures for type checking:

```python
from gitweave.utils import retry_on_network_error

@retry_on_network_error()
def typed_function(name: str, count: int) -> list[str]:
    return [name] * count

# Type checker knows return type is list[str]
result: list[str] = typed_function("test", 3)
```

## Thread Safety

The decorator is thread-safe and can be used in multi-threaded contexts:

```python
import threading
from gitweave.utils import retry_on_network_error

@retry_on_network_error()
def thread_safe_operation(repo: str) -> dict:
    return fetch_repo_data(repo)

# Safe to use in multiple threads
threads = [
    threading.Thread(target=thread_safe_operation, args=(repo,))
    for repo in repos
]
```

## See Also

- [Main GitWeave Documentation](../README.md)
- [Git Module](../git/README.md) - Uses retry for remote operations
- [Providers Module](../providers/README.md) - Uses retry for API calls
