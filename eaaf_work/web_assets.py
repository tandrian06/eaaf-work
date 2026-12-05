"""Tie every page to the exact scripts/styles shipped by its application version."""
import hashlib
import re

from fastapi.responses import HTMLResponse


def page(assets,filename,headers):
    html=(assets/filename).read_text(encoding='utf-8')
    def version(match):
        asset=assets/match['name']
        digest=hashlib.sha256(asset.read_bytes()).hexdigest()[:16]
        return match['prefix']+match['name']+'?v='+digest+'"'
    html=re.sub(r'(?P<prefix>(?:src|href)="/assets/)(?P<name>[^"?]+)"',version,html)
    return HTMLResponse(html,headers=headers)
