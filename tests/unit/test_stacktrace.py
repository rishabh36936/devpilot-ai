from __future__ import annotations

from backend.services.stacktrace import match_frame_to_path, normalise_signature, parse_stack_trace

PY = 'Traceback (most recent call last):\n  File "/app/svc/db.py", line 12, in connect\n    x()\n  File "/app/svc/api.py", line 40, in handler\n    connect()\nKeyError: \'user_id\'\n'
JAVA = (
    'Exception in thread "main" java.lang.IllegalStateException: pool closed\n\tat com.acme.db.Pool.acquire(Pool.java:88)\n'
    "\tat com.acme.svc.OrderService.create(OrderService.java:41)\nCaused by: java.io.IOException: broken pipe\n\tat java.base/sun.nio.ch.X.write(X.java:1)\n"
)
JS = "TypeError: Cannot read properties of undefined (reading 'id')\n    at getUser (/app/src/users.ts:27:15)\n    at /app/src/index.ts:9:3\n"


def test_python():
    t = parse_stack_trace(PY)
    assert (
        t.language == "python"
        and t.exception == "KeyError"
        and [f.function for f in t.frames] == ["connect", "handler"]
    )


def test_java_with_cause():
    t = parse_stack_trace(JAVA)
    assert t.language == "java" and t.exception.endswith("IllegalStateException") and t.frames[0].line == 88
    assert any("IOException" in c for c in t.caused_by)
    paths = ["src/main/java/com/acme/svc/OrderService.java", "src/main/java/com/other/OrderService.java"]
    assert match_frame_to_path(t.frames[1], paths) == paths[0]


def test_js():
    t = parse_stack_trace(JS)
    assert t.language == "javascript" and t.exception == "TypeError" and t.frames[0].function == "getUser"
    assert match_frame_to_path(t.frames[0], ["src/users.ts", "lib/users.ts"]) == "src/users.ts"


def test_signature_masks_volatile_numbers():
    a = normalise_signature("E", "timeout after 3021 ms id 0xdeadbeef", [])
    b = normalise_signature("E", "timeout after 17 ms id 0xabc123", [])
    assert a == b
