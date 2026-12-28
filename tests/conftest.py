import pytest


@pytest.fixture
def sample_data():
    usage = {
        "sessionID": "ses_x",
        "throughSeq": 9,
        "compacted": False,
        "compactionCount": 0,
        "estimatedTotal": 100,
        "window": {
            "measured": 100,
            "limit": 1000,
            "compactionTrigger": 850,
            "reserve": 150,
            "model": {"id": "m"},
        },
        "buckets": [
            {"id": "cm_catalog", "tokens": 10},
            {"id": "chat", "tokens": 30},
            {"id": "codemode", "tokens": 50},
            {"id": "mystery", "tokens": 10},
        ],
        "steps": [
            {
                "seq": 10,
                "messageID": "a1",
                "prompt": 40,
                "delta": 40,
                "primary": "chat",
                "label": "first",
            },
            {
                "seq": 20,
                "messageID": "a2",
                "prompt": 100,
                "delta": 60,
                "primary": "codemode",
                "label": "fetch",
            },
        ],
        "prompt": {
            "system": [{"label": "Base", "text": "BASE"}],
            "tools": [{"label": "read", "text": "READ"}],
        },
    }
    parts = [
        {
            "index": 0,
            "slot": "system",
            "wire": "system[0]",
            "role": "system",
            "category": "cm_catalog",
            "title": "Base",
            "chars": 4,
            "tokens": 10,
            "offsetTokens": 0,
            "ref": {"kind": "system", "source": "core/system"},
        },
        {
            "index": 1,
            "slot": "messages",
            "wire": "messages[0]",
            "role": "user",
            "category": "chat",
            "title": "Hello",
            "chars": 5,
            "tokens": 10,
            "offsetTokens": 10,
            "ref": {"kind": "message", "messageID": "u1"},
        },
        {
            "index": 2,
            "slot": "messages",
            "wire": "messages[1]",
            "role": "tool",
            "category": "codemode",
            "title": "webfetch",
            "chars": 9,
            "tokens": 50,
            "offsetTokens": 20,
            "ref": {
                "kind": "part",
                "messageID": "a1",
                "partID": "call_1",
                "toolName": "webfetch",
            },
        },
        {
            "index": 3,
            "slot": "messages",
            "wire": "messages[2]",
            "role": "assistant",
            "category": "chat",
            "title": "Done",
            "chars": 4,
            "tokens": 5,
            "offsetTokens": 70,
            "ref": {"kind": "part", "messageID": "a2", "index": 0},
        },
    ]
    raw = {"sessionID": "ses_x", "throughSeq": 12, "parts": parts}
    context = [
        {"id": "u1", "type": "user", "text": "Hello"},
        {
            "id": "a1",
            "type": "assistant",
            "content": [
                {
                    "type": "tool",
                    "id": "call_1",
                    "name": "webfetch",
                    "input": {"url": "x"},
                    "state": {
                        "status": "completed",
                        "content": [{"type": "text", "text": "RESULT"}],
                    },
                }
            ],
        },
        {
            "id": "a2",
            "type": "assistant",
            "content": [{"type": "text", "text": "Done"}],
        },
    ]
    return usage, raw, context
