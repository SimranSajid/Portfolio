
import os
import json
import logging

from groq import Groq, GroqError
from rest_framework.decorators import api_view
from rest_framework.response import Response
from .portfolio_knowledge import PORTFOLIO_CONTEXT

logger = logging.getLogger(__name__)


@api_view(['GET'])
def test_api(request):
    return Response({
        "message": "Hello! MIRA's backend is working.",
        "status": "success"
    })


@api_view(['GET', 'POST'])
def chat_api(request):

    if request.method == 'GET':
        return Response({
            "message": "Welcome to MIRA's Chat API!",
            "instruction": "Send a POST request with a message."
        })

    user_message = request.data.get('message', '').strip()

    if not user_message:
        return Response({
            "error": "Please enter a message."
        }, status=400)

    raw_history = request.data.get("history", [])
    if not isinstance(raw_history, list):
        return Response({"error": "Conversation history must be a list."}, status=400)

    validated_history = []
    for entry in raw_history:
        if not isinstance(entry, dict):
            return Response({"error": "Conversation history contains an invalid message."}, status=400)

        role = entry.get("role")
        content = entry.get("content")
        if (
            not isinstance(role, str)
            or role not in {"user", "assistant"}
            or not isinstance(content, str)
            or not content.strip()
        ):
            return Response({"error": "Conversation history contains an invalid message."}, status=400)

        validated_history.append({"role": role, "content": content.strip()})

    # Keep the latest prior messages; the current message is appended separately below.
    validated_history = validated_history[-10:]

    api_key = os.getenv("GROQ_API_KEY")

    if not api_key:
        return Response({
            "error": "AI service is not configured."
        }, status=500)

    try:
        client = Groq(api_key=api_key)

        completion = client.chat.completions.create(
        model="openai/gpt-oss-120b",

        messages=[
            {
                "role": "system",
                "content": PORTFOLIO_CONTEXT
            }
        ] + validated_history + [
            {
                "role": "user",
                "content": user_message
            }
        ],

        temperature=0.4,
        max_completion_tokens=1600,
        reasoning_effort="low",

        response_format={
            "type": "json_schema",
            "json_schema": {
                "name": "mira_response",
                "strict": True,
                "schema": {
                    "type": "object",
                    "properties": {
                        "answer": {"type": "string"},
                        "navigate_to": {"type": ["string", "null"]},
                    },
                    "required": ["answer", "navigate_to"],
                    "additionalProperties": False,
                },
            },
        }
    )

    except GroqError as error:
        upstream_response = getattr(error, "response", None)
        headers = getattr(upstream_response, "headers", {})
        request_id = headers.get("x-groq-id") or headers.get("x-request-id")
        logger.error(
            "Groq API error status=%s request_id=%s message=%s",
            getattr(error, "status_code", None),
            request_id,
            getattr(error, "message", str(error)),
        )
        return Response({
            "error": "MIRA couldn't generate a response right now."
        }, status=502)

    except Exception:
        logger.exception("Unexpected error while requesting a MIRA completion")
        return Response({
            "error": "MIRA couldn't generate a response right now."
        }, status=502)

    usage = getattr(completion, "usage", None)
    choices = getattr(completion, "choices", [])
    finish_reason = getattr(choices[0], "finish_reason", None) if choices else None
    logger.info(
        "Groq completion usage prompt_tokens=%s completion_tokens=%s finish_reason=%s",
        getattr(usage, "prompt_tokens", None),
        getattr(usage, "completion_tokens", None),
        finish_reason,
    )

    try:
        groq_response = completion.choices[0].message.content
    except (TypeError, IndexError, AttributeError) as error:
        logger.error("Groq completion response was missing message content: %s", error)
        return Response({
            "error": "MIRA couldn't generate a response right now."
        }, status=502)

    try:
        data = json.loads(groq_response)
    except (json.JSONDecodeError, TypeError) as error:
        logger.error("MIRA completion JSON parsing failed: %s", error)
        return Response({
            "error": "MIRA couldn't generate a response right now."
        }, status=502)

    if not isinstance(data, dict):
        logger.error("MIRA completion JSON was not an object")
        return Response({
            "error": "MIRA couldn't generate a response right now."
        }, status=502)

    # Reject empty or invalid answer text rather than returning a blank success.
    answer = data.get("answer")
    if not isinstance(answer, str) or not answer.strip():
        logger.error("MIRA completion contained an empty or invalid answer")
        return Response({
            "error": "MIRA couldn't generate a response right now."
        }, status=502)
    answer = answer.strip()

    # Extract MIRA's navigation destination
    navigate_to = data.get("navigate_to")

    # Allow navigation only to valid portfolio sections
    ALLOWED_SECTIONS = {
        "about",
        "technologies",
        "experience",
        "projects",
        "certificates",
        "contact"
    }

    if not isinstance(navigate_to, str) or navigate_to not in ALLOWED_SECTIONS:
        navigate_to = None

    return Response({
        "user_message": user_message,
        "answer": answer,
        "navigate_to": navigate_to,
        "status": "success"
    })

