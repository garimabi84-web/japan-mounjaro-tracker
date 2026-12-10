"""Reject clinic-specific runtime decisions and literal commercial data."""
import ast
import json
import re
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SOURCE_HOSTS={__import__('urllib.parse',fromlist=['urlsplit']).urlsplit(x['website']).hostname for x in json.loads((ROOT/'data/source_registry.json').read_text()).values()}
ROW_IDS={row['id'] for row in json.loads((ROOT/'catalog.json').read_text())['clinics']}
COMMERCIAL={'prices','fees','source_pack_prices','purchase_limit_pens','limited_supply_prices',
            'reservation_status','price_variants','supply_status','price_effective_from'}
AMOUNT=re.compile(r'(?:[¥￥]\s*[\d,]{3,}|(?<![\\\d])\d[\d,]{2,}\s*(?:円|엔))')
ID=re.compile(r'^(?:found|national)-[\da-f]{10,}$')

class Runtime(ast.NodeVisitor):
    def __init__(self):
        self.errors=[]
    def visit_FunctionDef(self,node):
        if node.name not in ('self_test','browser_self_test'):
            self.generic_visit(node)
    def visit_Constant(self,node):
        v=node.value
        if isinstance(v,str) and (v in ROW_IDS or ID.fullmatch(v) or AMOUNT.search(v) or v in SOURCE_HOSTS or any(v.startswith('https://'+h+'/') for h in SOURCE_HOSTS)):
            self.errors.append((node.lineno,'clinic ID or literal fee/price',str(v)[:64]))
    def visit_Assign(self,node):
        for t in node.targets:
            if isinstance(t,ast.Subscript) and isinstance(t.slice,ast.Constant) and t.slice.value in COMMERCIAL:
                if any(isinstance(n,ast.Constant) and isinstance(n.value,(int,float)) and n.value>0 for n in ast.walk(node.value)) and isinstance(node.value,(ast.Dict,ast.List,ast.Constant)):
                    self.errors.append((node.lineno,'literal operational field',t.slice.value))
        self.generic_visit(node)

def check(path):
    src=path.read_text()
    if path.suffix=='.py':
        visitor=Runtime()
        visitor.visit(ast.parse(src))
        return visitor.errors
    errors=[]
    for i,line in enumerate(src.splitlines(),1):
        if re.search(r'''(?:\.id|clinic_id)\s*={2,3}\s*['"][\w-]+['"]''',line) or AMOUNT.search(line):
            errors.append((i,'literal clinic rule or commercial amount',line.strip()[:80]))
    return errors

def main():
    files=[*(p for p in ROOT.rglob('*.py') if 'tests' not in p.relative_to(ROOT).parts and p.resolve()!=Path(__file__).resolve()),*ROOT.glob('*.js'),ROOT/'index.template.html',
           *(ROOT/'.github/workflows').glob('*.yml')]
    failures=[]
    for path in files:
        if path.name=='monitor.js':
            continue   # generated dataset, checked against the source catalog at build
        for item in check(path):
            failures.append((str(path.relative_to(ROOT)),*item))
    for item in failures:
        print(*item,sep=' | ')
    if failures:
        sys.exit(1)
    print('No literal clinic decisions or commercial amounts in runtime sources/workflows')
if __name__=='__main__':
    main()
