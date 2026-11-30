"""Apply reviewed notice-link corrections during every data read/build, without network access."""
CKK_NOTICE = {'date':'2026-11-30','link_type':'post','evidence_url':'https://theqoo.net/square/4422170245','evidence_note':'개별 게시물 주소와 공지 캡처를 공유한 제3자 게시글; X 본문 직접 열람 미완료','channel':'X (개별 게시물 주소 확보·간접 확인)','url':'https://x.com/ckkonlineclinic/status/2127222346239152323','account_url':'https://x.com/ckkonlineclinic','text':'마운자로 입고 중단, 결제 주문 원칙적 취소·환불, 미진료 예약 취소 공지.','kind':'공급 중단','review':'간접 확인 · 원문 접속 미검증'}
def apply_notice_corrections(cat):
    for c in cat.get('clinics',[]):
        if c.get('id')!='ckk':continue
        rows=c.get('notices',[]) or []
        # Replace stale copies of this specific notice, preserve unrelated/newer notices.
        def old(n):
            return (n.get('date')=='2026-11-30' and (n.get('kind')=='공급 중단' or '입고 중단' in n.get('text',''))) or 'xitter.cf/sarasiru' in n.get('url','') or n.get('url')==CKK_NOTICE['url']
        c['notices']=[dict(CKK_NOTICE)]+[n for n in rows if not old(n)]
        if not c.get('supply_status') or c.get('supply_status')=='공급 중단 (11/30 공지)':
            c['supply_status']='공급 중단 (11/30 공지·간접 확인)'
        if not c.get('reservation_status') or c.get('reservation_status')=='기존 주문 취소·환불 공지':
            c['reservation_status']='기존 주문 취소·환불 공지 (간접 확인)'
    return cat

def verify_notice_corrections(cat):
    c=next(x for x in cat['clinics'] if x['id']=='ckk')
    n=next(x for x in c['notices'] if x.get('url')==CKK_NOTICE['url'])
    assert n['review']==CKK_NOTICE['review'], n
    assert n['evidence_url']==CKK_NOTICE['evidence_url'], n
    assert not any('xitter.cf/sarasiru' in x.get('url','') for x in c['notices'])
    print('CKK notice URL and indirect-evidence label verified in generated site')

if __name__=='__main__':
    import json,re
    from pathlib import Path
    import sys
    if '--verify-html' in sys.argv:
        h=Path('index.html').read_text(encoding='utf-8')
        m=re.search(r'<script\b[^>]*\bid=["\']seed["\'][^>]*>(.*?)</script>',h,re.S)
        assert m, 'missing seed JSON'
        verify_notice_corrections(json.loads(m[1]))
    else:
        cat={'clinics':[{'id':'ckk','notices':[{'date':'2026-11-30','kind':'공급 중단','url':'https://xitter.cf/sarasiru?sort=popular','review':'확인'}]}]}
        apply_notice_corrections(cat)
        apply_notice_corrections(cat)
        assert len(cat['clinics'][0]['notices'])==1
        verify_notice_corrections(cat)
