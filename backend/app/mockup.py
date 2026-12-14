"""Keeps the phone mockup (github.com/DeveloperDowny/phone-mockup-ui-for-nitya-sahachar) in step with a live call.

During an emergency the call flow (engine.py) posts each turn to the mockup's /api/alert webhook: the stage,
the symptoms (short Hinglish labels for the phone screens), what the elder said and what Sahachar replied.
Posting runs in the background, so a slow or missing mockup never delays the call. The stages themselves are
decided in rules.alert().

The mockup is also where family, neighbour and care giver tap Yes/No, so before moving to stage 3 the call
asks the mockup whether anyone responded.
"""

import logging
import threading

import httpx

from app import config

log = logging.getLogger("sahachar.mockup")


def _post(url, payload):
    try:
        httpx.post(url, json=payload, timeout=5).raise_for_status()
    except Exception as e:  # the mockup is a demo screen: never let it break a call
        log.warning("Could not send the alert to the phone mockup: %s", e)


def post(stage, symptoms=(), said=None, replies=(), note=None, alert_id=None, resolved=False):
    """Sends one emergency turn to the mockup in the background. Returns the payload, or None when off.
    `alert_id` names this emergency (it survives a call back); `resolved` closes it on the mockup."""
    url = config.MOCKUP_WEBHOOK_URL
    if not url:
        return None
    payload = {"stage": stage, "symptoms": list(symptoms), "replies": [r for r in replies if r]}
    if alert_id:
        payload["alertId"] = alert_id
    if resolved:
        payload["resolved"] = True
    if said:
        payload["said"] = said.strip()
    if note:
        payload["note"] = note
    threading.Thread(target=_post, args=(url, payload), daemon=True).start()
    return payload


NOTHING = {"responded": False, "resolved": False}


def status(alert_id=None):
    """What the family did on the mockup for this emergency: tapped Yes/No (responded), or confirmed she is safe
    (resolved, from "Is she safe? → Yes"). Answers for another alert, or errors, count as nothing."""
    url = config.MOCKUP_WEBHOOK_URL
    if not url:
        return dict(NOTHING)
    try:
        response = httpx.get(url, timeout=3)
        response.raise_for_status()
        data = response.json()
    except Exception as e:
        log.warning("Could not read the phone mockup: %s", e)
        return dict(NOTHING)
    if alert_id and data.get("alertId") != alert_id:
        return dict(NOTHING)
    return {"responded": bool(data.get("responded")), "resolved": bool(data.get("resolved"))}
