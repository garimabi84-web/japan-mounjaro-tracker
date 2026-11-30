"""Apply reviewed notice-link corrections during every data read/build, without network access."""
CKK_NOTICE = {'date':'2026-11-30','link_type':'post','evidence_url':'https://theqoo.net/square/4422170245','evidence_note':'개별 게시물 주소와 공지 캡처를 공유한 제3자 게시글; X 본문 직접 열람 미완료','channel':'X (개별 게시물 주소 확보·간접 확인)','url':'https://x.com/ckkonlineclinic/status/2127222346239152323','account_url':'https://x.com/ckkonlineclinic','text':'마운자로 입고 중단, 결제 주문 원칙적 취소·환불, 미진료 예약 취소 공지.','kind':'공급 중단','review':'간접 확인 · 원문 접속 미검증'}
def add_geunal_record(cat):
    # Official Korean information confirms clinic identity and treatment channels,
    # but not dose-specific fees. Keep all prices empty until verified.
    if any(c.get('id')=='geunal-osaka' or 'geunal.jp' in c.get('url','') or 'geunal-online.vercel.app' in c.get('url','') for c in cat.get('clinics',[])):
        return
    cat.setdefault('clinics',[]).append({
        'id':'geunal-osaka','name':'그날클리닉 (GEUNAL 美容外科) · 오사카 우메다',
        'region':'간사이','city':'오사카 우메다','foreign':'yes','online':'yes','ship':'unknown',
        'status':'active','discovery':'korean_official','channel':'한국어 공식 진료 안내',
        'mode':'대면·온라인','prices':{d:None for d in ('2.5','5','7.5','10','12.5','15')},
        'price_verified':False,'price_review_pending':True,'price_review_reason':'공식 용량별 가격표 미확인',
        'basis':'공식 용량별 가격 미확인; SNS 비교가를 공식가로 채택하지 않음',
        'fees':'온라인 안내에는 진료비·배송비 0엔 표기; 세부 적용 조건 확인 필요',
        'url':'https://geunal-online.vercel.app/ko','official_domain':'geunal.jp',
        'booking_type':'none','booking_url':'','booking_method':'의료기관 직접 문의',
        'booking_notes':'실제 처방 여부·재고는 의료기관 판단',
        'updated':'2026-11-30','notes':'한국어 진료 안내에서 일본 체류 환자 대상 영상 진료와 오사카 대면 진료 확인. 전국 배송 조건은 직접 검증하지 못함.',
        'address':'','events':[],'promotions':[],
        'notice_channels':['https://geunal.jp/','https://x.com/geunal_online'],
        'notices':[{'date':'2026-11-30','channel':'X 공개 색인 (원문 미열람)','url':'https://www.nitter.cf/geunal_online','link_type':'repost','account_url':'https://x.com/geunal_online','text':'공개 검색 결과에 정상 입고 안내와 11/30 13시 온라인 진료 확대 홍보가 노출됨. 실제 입고량 및 개별 게시물 원문 미확인.','kind':'공급·진료 안내','review':'간접 확인 · 원문 접속 미검증'}]
    })

def apply_notice_corrections(cat):
    if cat.get('doses'):add_geunal_record(cat)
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
