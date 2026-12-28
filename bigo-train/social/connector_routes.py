"""Authenticated workspace endpoints; every outbound action is explicitly requested."""
from collections.abc import Callable

from fastapi import APIRouter, Depends, Form
from fastapi.responses import JSONResponse

from social import bluesky
from social.guard import require_account

router = APIRouter()
PRIVATE_HEADERS = {'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex, nofollow'}


def _response(action: Callable, *args) -> JSONResponse:
    try:
        return JSONResponse(action(*args), headers=PRIVATE_HEADERS)
    except bluesky.ConnectorError as error:
        headers = dict(PRIVATE_HEADERS)
        if error.retry_after:
            headers['Retry-After'] = str(error.retry_after)
        return JSONResponse({'detail': error.detail}, status_code=error.status, headers=headers)


@router.get('/api/connectors/status')
def status(account: dict = Depends(require_account)):
    return _response(lambda: {'bluesky': bluesky.connection_status(account['id'])})


@router.post('/account/connectors/bluesky')
def connect(handle: str = Form(''), app_password: str = Form(''), account: dict = Depends(require_account)):
    return _response(bluesky.connect, account['id'], handle, app_password)


@router.post('/account/connectors/bluesky/disconnect')
def disconnect(account: dict = Depends(require_account)):
    return _response(bluesky.disconnect, account['id'])


@router.get('/api/connectors/bluesky/feed')
def feed(actor: str = '', cursor: str = '', account: dict = Depends(require_account)):
    return _response(bluesky.public_feed, actor, cursor)


@router.get('/api/connectors/bluesky/conversations')
def conversations(cursor: str = '', account: dict = Depends(require_account)):
    return _response(bluesky.conversations, account['id'], cursor)


@router.get('/api/connectors/bluesky/conversations/{convo_id}/messages')
def messages(convo_id: str, cursor: str = '', account: dict = Depends(require_account)):
    return _response(bluesky.messages, account['id'], convo_id, cursor)


@router.post('/api/connectors/bluesky/conversations/{convo_id}/messages')
def send(convo_id: str, text: str = Form(''), account: dict = Depends(require_account)):
    return _response(bluesky.send_message, account['id'], convo_id, text)


@router.post('/api/connectors/bluesky/posts')
def post(text: str = Form(''), account: dict = Depends(require_account)):
    return _response(bluesky.create_post, account['id'], text)


@router.post('/api/connectors/bluesky/conversations/{convo_id}/read')
def mark_read(convo_id: str, last_id: str = Form(''), account: dict = Depends(require_account)):
    return _response(bluesky.mark_read, account['id'], convo_id, last_id)
