import json, urllib.request, urllib.parse, urllib.error, getpass, os, re
from pathlib import Path
ROOT=Path(__file__).resolve().parent
CONFIG=ROOT/'telegram_private.json'
def api(token,method,**params):
    if not re.fullmatch(r'\d+:[A-Za-z0-9_-]+',token): raise RuntimeError('Token heeft een ongeldig formaat.')
    try:
        with urllib.request.urlopen('https://api.telegram.org/bot'+token+'/'+method,data=urllib.parse.urlencode(params).encode(),timeout=20) as r: result=json.load(r)
    except urllib.error.HTTPError as e:
        try: desc=json.load(e).get('description','')
        except Exception: desc=''
        raise RuntimeError(f'Telegram HTTP {e.code}: '+desc.replace(token,'[verborgen]')) from None
    except Exception: raise RuntimeError('Verbinding mislukt. Controleer internet.') from None
    if not result.get('ok'): raise RuntimeError('Telegram heeft het verzoek geweigerd.')
    return result['result']
def send(message):
    if os.getenv("TELEGRAM_TOKEN") and os.getenv("TELEGRAM_CHAT_ID"):
        cfg={"token":os.environ["TELEGRAM_TOKEN"],"chat_id":os.environ["TELEGRAM_CHAT_ID"]}
    elif CONFIG.exists(): cfg=json.loads(CONFIG.read_text())
    else: return False
    api(cfg['token'],'sendMessage',chat_id=cfg['chat_id'],text=message[:4000]); return True
def _cfg():
    if os.getenv("TELEGRAM_TOKEN") and os.getenv("TELEGRAM_CHAT_ID"):
        return {"token":os.environ["TELEGRAM_TOKEN"],"chat_id":os.environ["TELEGRAM_CHAT_ID"]}
    if CONFIG.exists(): return json.loads(CONFIG.read_text())
    return None
def send_document(filename,data,caption=''):
    """Stuurt een bestand (bytes) naar de eigen Telegram-chat. Max 50 MB (Telegram-limiet voor bots)."""
    cfg=_cfg()
    if not cfg: return False
    if not re.fullmatch(r'\d+:[A-Za-z0-9_-]+',cfg['token']): raise RuntimeError('Token heeft een ongeldig formaat.')
    if len(data)>45*1024*1024: raise RuntimeError('Backup te groot voor Telegram.')
    boundary='----cpl'+os.urandom(8).hex()
    parts=[]
    for k,v in (('chat_id',str(cfg['chat_id'])),('caption',caption[:1000])):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="document"; filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()+data+b'\r\n')
    parts.append(f'--{boundary}--\r\n'.encode())
    req=urllib.request.Request('https://api.telegram.org/bot'+cfg['token']+'/sendDocument',data=b''.join(parts),
                               headers={'Content-Type':'multipart/form-data; boundary='+boundary})
    try:
        with urllib.request.urlopen(req,timeout=60) as r: ok=json.load(r).get('ok')
    except urllib.error.HTTPError as e: raise RuntimeError(f'Telegram HTTP {e.code} bij backup') from None
    except Exception: raise RuntimeError('Verbinding mislukt bij backup.') from None
    if not ok: raise RuntimeError('Telegram heeft de backup geweigerd.')
    return True
def setup():
    if not (ROOT/'bot.py').is_file(): raise RuntimeError('Plaats deze bestanden in de map met bot.py en START_PAPER.bat, niet in een aparte fix-map.')
    token=getpass.getpass('Plak je bot-token (onzichtbaar): ').strip()
    me=api(token,'getMe'); print('Bot: @'+me['username'])
    cid=input('Vul je eigen numerieke Telegram ID in: ').strip()
    if not re.fullmatch(r'[1-9]\d*',cid): raise RuntimeError('Gebruik alleen het positieve numerieke ID, niet je gebruikersnaam.')
    api(token,'sendMessage',chat_id=cid,text='Crypto Paper Lab: koppeling geslaagd. Alleen nepgeld.')
    CONFIG.write_text(json.dumps({'token':token,'chat_id':cid}),encoding='utf-8'); os.chmod(CONFIG,0o600)
    print('Gelukt! Testbericht verzonden. Je kunt START_PAPER.bat openen.')
    print('Bewaar telegram_private.json prive en deel het niet.')
if __name__=='__main__':
    try: setup()
    except Exception as e: print('Setup mislukt:',e); raise SystemExit(1)
