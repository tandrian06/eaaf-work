"""Tie every page to the exact scripts/styles shipped by its application version."""
import hashlib
import re

from fastapi.responses import HTMLResponse


def page(assets,filename,headers):
    html=(assets/filename).read_text(encoding='utf-8')
    html=html.replace('</head>', '<link rel="manifest" href="/assets/manifest.webmanifest">'
                      '<link rel="apple-touch-icon" href="/assets/everyday-192.png">'
                      '<meta name="theme-color" content="#465b3c">'
                      '<meta name="apple-mobile-web-app-capable" content="yes">'
                      '<link rel="stylesheet" href="/assets/pwa.css">'
                      '<script src="/assets/pwa.js" defer></script>'
                      '<link rel="stylesheet" href="/assets/everyday-ux.css">'
                      '<script src="/assets/everyday-navigation.js" defer></script></head>')
    def version(match):
        asset=assets/match['name']
        digest=hashlib.sha256(asset.read_bytes()).hexdigest()[:16]
        return match['prefix']+match['name']+'?v='+digest+'"'
    html=re.sub(r'(?P<prefix>(?:src|href)="/assets/)(?P<name>[^"?]+)"',version,html)
    return HTMLResponse(html,headers=headers)
