"""Conservative official document and image-price evidence recovery."""
import html
import io
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from price_engine_v2 import BRAND, DOSE, YEN, OTHER, norm

def pdf_html(body):
    """Only expose selectable-text rows; never infer column alignment from PDF."""
    from pypdf import PdfReader
    lines=[]
    try:
        reader=PdfReader(io.BytesIO(body))
        for page in reader.pages[:30]:
            for line in (page.extract_text(extraction_mode='layout') or '').splitlines():
                line=norm(line.strip())
                if BRAND.search(line) and not OTHER.search(line) and DOSE.search(line) and YEN.search(line):
                    lines.append('<p>'+html.escape(line)+'</p>')
    except Exception as exc:
        raise ValueError('PDF text extraction failed') from exc
    return ('<html><body>'+''.join(lines)+'</body></html>').encode('utf-8')

def image_links(soup,url):
    host=urlsplit(url).hostname
    out={}
    for img in soup.select('img'):
        label=' '.join([img.get('alt',''),img.get('title',''),img.get('src',''),img.get('data-src','')])
        product=bool(re.search(r'マンジャロ|mounjaro|manjaro|마운자로|tirzepatide',label,re.I))
        fee=bool(re.search(r'料金|price|価格表|가격표|費用|价格|價格',label,re.I))
        if not (product or fee):continue
        u=urljoin(url,img.get('data-src') or img.get('src',''))
        p=urlsplit(u)
        if p.scheme=='https' and p.hostname==host:
            score=0 if product and fee else 1 if fee else 2
            out[u]=min(score,out.get(u,score))
    return sorted(out,key=lambda u:(out[u],len(u),u))

def read_image(session,url):
    """OCR twice; return a review lead only, never an automatically verified price."""
    with session.get(url,timeout=(5,12),stream=True,allow_redirects=False) as r:
        r.raise_for_status()
        if r.status_code!=200 or not r.headers.get('Content-Type','').startswith('image/'):
            raise ValueError('not a public image')
        data=bytearray()
        for chunk in r.iter_content(65536):
            data.extend(chunk)
            if len(data)>5_000_000:raise ValueError('image exceeds 5 MB')
    texts=[]
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'image'
        path.write_bytes(data)
        for mode in ('6','11'):
            p=subprocess.run(['tesseract',str(path),'stdout','-l','jpn+kor+eng','--psm',mode],
                             capture_output=True,text=True,timeout=25,check=True)
            texts.append(norm(p.stdout))
    matched=all(BRAND.search(t) and DOSE.search(t) and YEN.search(t) for t in texts)
    return dict(url=url,status='price_text_candidate' if matched else 'no_consistent_price_text',
                excerpts=[t[:700] for t in texts] if matched else [])
