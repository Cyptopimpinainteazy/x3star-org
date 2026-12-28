"""Personal workspace and native messaging HTTP boundaries."""
from urllib.parse import urlencode
from pathlib import Path
from fastapi import APIRouter, Depends, Form, Path as RoutePath, Query, Request
from fastapi.responses import RedirectResponse, FileResponse
from fastapi import HTTPException
from social import workspace
from social.catalog import PLATFORMS
from social.community_routes import render
from social.guard import require_account
from social.routes import current_account

router = APIRouter()


@router.get('/workspace')
def workspace_page(request: Request, view: str = 'feed'):
    account = current_account(request)
    if account is None:
        path = request.url.path + ('?' + request.url.query if request.url.query else '')
        return RedirectResponse('/login?' + urlencode({'next':path}),status_code=303)
    view = view if view in ('feed','watch','inbox','connections') else 'feed'
    return render(request,'workspace.html','Your connected workspace',
                  'Read, watch and talk from your X3·STAR workspace.',noindex=True,view=view,
                  platform_capabilities=capabilities(),saved_sources=workspace.sources(account['id'],request.url.hostname or 'localhost'))


def capabilities():
    result=[]
    for slug, meta in PLATFORMS.items():
        if slug == 'bluesky':
            detail='Public text feeds. Connect your Bluesky-operated account to publish and use its inbox.'
            mode='Feed + authorized inbox'
        elif slug == 'youtube':
            detail='User-selected videos in the official player. Account inbox and subscriptions are not imported.'
            mode='Video player'
        elif slug == 'twitch':
            detail='Official stream and channel-chat players. Twitch sign-in and browser cookie rules still apply.'
            mode='Stream + channel chat'
        else:
            detail='Use the platform website in the desktop companion. A unified private inbox API is not connected.'
            mode='Desktop web session'
        result.append({'slug':slug,'name':meta['name'],'mode':mode,'detail':detail})
    return result


@router.get('/api/workspace/sources')
def get_sources(request: Request, account:dict=Depends(require_account)):
    return {'sources':workspace.sources(account['id'],request.url.hostname or 'localhost')}


@router.post('/api/workspace/sources')
def create_source(request:Request,platform:str=Form(''),value:str=Form(''),label:str=Form(''),account:dict=Depends(require_account)):
    return {'source':workspace.add_source(account['id'],platform,value,label,request.url.hostname or 'localhost')}


@router.post('/api/workspace/sources/{source_id}/remove')
def delete_source(source_id:int=RoutePath(...,ge=1,le=9223372036854775807),account:dict=Depends(require_account)):
    workspace.remove_source(account['id'],source_id)
    return {'removed':True}


@router.get('/api/inbox/threads')
def inbox(account:dict=Depends(require_account)):
    return {'threads':workspace.list_threads(account['id'])}


@router.post('/api/inbox/threads')
def start(username:str=Form(''),account:dict=Depends(require_account)):
    return {'thread':workspace.start_thread(account['id'],username)}


@router.get('/api/inbox/threads/{thread_id}/messages')
def read(thread_id:int=RoutePath(...,ge=1,le=9223372036854775807),before:int=Query(0,ge=0,le=9223372036854775807),account:dict=Depends(require_account)):
    return workspace.messages(account['id'],thread_id,before)


@router.post('/api/inbox/threads/{thread_id}/messages')
def send(thread_id:int=RoutePath(...,ge=1,le=9223372036854775807),text:str=Form(''),nonce:str=Form(''),account:dict=Depends(require_account)):
    return {'message':workspace.send_message(account['id'],thread_id,text,nonce)}


@router.post('/api/inbox/threads/{thread_id}/read')
def mark_read(thread_id:int=RoutePath(...,ge=1,le=9223372036854775807),last_id:int=Form(0,ge=0,le=9223372036854775807),account:dict=Depends(require_account)):
    workspace.mark_read(account['id'],thread_id,last_id)
    return {'read':True}


@router.post('/api/inbox/block')
def block(username:str=Form(''),account:dict=Depends(require_account)):
    workspace.set_block(account['id'],username,True)
    return {'blocked':True}


@router.post('/api/inbox/unblock')
def unblock(username:str=Form(''),account:dict=Depends(require_account)):
    workspace.set_block(account['id'],username,False)
    return {'blocked':False}


DESKTOP_ARCHIVE = Path(__file__).resolve().parents[2] / 'desktop' / 'release' / 'X3Star-linux-x64.tar.gz'


@router.get('/desktop')
def desktop_page(request: Request):
    return render(request, 'desktop.html', 'Your platforms in one desktop window',
                  'The X3·STAR desktop companion keeps platform websites and your connected workspace in one app.',
                  desktop_available=DESKTOP_ARCHIVE.is_file())


@router.get('/downloads/x3star-linux-x64.tar.gz')
def desktop_download():
    if not DESKTOP_ARCHIVE.is_file():
        raise HTTPException(404, 'Desktop package has not been built on this server.')
    return FileResponse(DESKTOP_ARCHIVE, media_type='application/gzip', filename='X3Star-linux-x64.tar.gz')
