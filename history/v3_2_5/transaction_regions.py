from presentation_shared import DEPLOY_ROOT, load_version_json
"""Address membership, historical contracts, and labeled synthetic examples."""
import json
from pathlib import Path
from functools import lru_cache
ROOT=Path(__file__).resolve().parent
@lru_cache(maxsize=1)
def data():
    return load_version_json((ROOT/'data/transaction-buildings.json'))
@lru_cache(maxsize=1)
def index():
    return {b['address']:b for b in data()['buildings']}
def members(base,selected):
    return [dict(b,trades=[t for t in b['trades'] if selected=='all' or t['kind']==selected]) for a in base['transactionAddresses'] if (b:=index().get(a)) and (selected=='all' or selected in b['kinds'])]
def trades_for(base,selected):
    return [t for b in members(base,selected) for t in b['trades']]
def details(base,selected):
    return dict(transactionBuildings=members(base,selected),tradePeriod=data()['period'],priceTable=[],geometry=None if base.get('groupType')=='apartment' else base['geometry'])

def budget_members(base,selected,deal,amount,deposit,rent):
    result=[]
    for b in members(base,selected):
        rows=[t for t in b['trades'] if t['deal']==deal]
        if not rows: continue
        price=sum(t['price'] for t in rows)/len(rows)
        monthly=sum(t['rent'] for t in rows)/len(rows)
        if price <= (deposit if deal=='월세' else amount) and (deal!='월세' or monthly<=rent):
            result.append(dict(b,trades=rows))
    return result

def filter_base(base,selected,deal,amount,deposit,rent):
    buildings=budget_members(base,selected,deal,amount,deposit,rent)
    if not buildings:return None
    addresses={b['address'] for b in buildings}
    return dict(base,transactionAddresses=[a for a in base['transactionAddresses'] if a in addresses],
                transactionBuildings=[b for b in base['transactionBuildings'] if b['address'] in addresses])
