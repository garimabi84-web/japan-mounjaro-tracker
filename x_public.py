"""Read public posts from an attributable account and tie media to its author."""
import os
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from discover import fetch_yahoo
from x_image_ocr import status_id, valid_media

def timeline(session, handle, token):
    def get(path, params=None):
        response=session.get('https://api.x.com/2/'+path,params=params,
                             headers={'Authorization':'Bearer '+token},timeout=(4,12),allow_redirects=False)
        response.raise_for_status()
        return response.json()
    user=get('users/by/username/'+handle)['data']
    if user['username'].lower()!=handle:
        raise ValueError('X account mismatch')
    data=get('users/'+user['id']+'/tweets',{'max_results':50,'exclude':'retweets,replies',
             'tweet.fields':'attachments,author_id,note_tweet','expansions':'attachments.media_keys','media.fields':'type,url'})
    media={m['media_key']:m['url'] for m in data.get('includes',{}).get('media',[])
           if m.get('type')=='photo' and valid_media(m.get('url',''))}
    for post in data.get('data',[]):
        if post.get('author_id')!=user['id']:
            continue
        yield ('https://x.com/'+handle+'/status/'+post['id'],post.get('note_tweet',{}).get('text') or post['text'],
               [media[k] for k in post.get('attachments',{}).get('media_keys',[]) if k in media], 'X API')

def public_posts(session, handle, known, errors):
    seen=set()
    if os.environ.get('X_BEARER_TOKEN'):
        try:
            for post in timeline(session,handle,os.environ['X_BEARER_TOKEN']):
                seen.add(status_id(post[0]))
                yield post
        except (ValueError,KeyError,OSError) as exc:
            errors.append('X API: '+str(exc)[:130])
    for query in ('from:'+handle+' マンジャロ','from:'+handle):
        try:
            for _,url,text,media in fetch_yahoo(session,query,require_term=False,include_media=True):
                sid=status_id(url)
                if sid and sid not in seen and urlsplit(url).path.split('/')[1].lower()==handle:
                    seen.add(sid)
                    yield 'https://x.com/'+handle+'/status/'+sid,text,media,'X 공개 색인'
        except (OSError,ValueError) as exc:
            errors.append('공개 색인: '+str(exc)[:130])
    # Refresh specific previously found posts using X's own public oEmbed.
    for url in known[:8]:
        sid=status_id(url)
        if not sid or sid in seen or urlsplit(url).path.split('/')[1].lower()!=handle:
            continue
        try:
            response=session.get('https://publish.twitter.com/oembed',params={'url':url},timeout=(10,18))
            response.raise_for_status()
            payload=response.json()
            author=urlsplit(payload['author_url'])
            if author.hostname not in ('twitter.com','x.com') or author.path.strip('/').lower()!=handle:
                continue
            quote=BeautifulSoup(payload['html'],'html.parser').select_one('blockquote.twitter-tweet')
            if quote and quote.p and any(status_id(a['href'])==sid for a in quote.select('a[href]')):
                seen.add(sid)
                yield url,quote.p.get_text(' ',strip=True),[], 'X 공식 임베드'
        except (KeyError,OSError,ValueError) as exc:
            errors.append('X oEmbed: '+str(exc)[:100])
