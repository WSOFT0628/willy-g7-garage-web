#!/usr/bin/env python3
"""Fetch CPC (台灣中油) retail list prices and update fuel-prices.json when they change.

Source: 政府資料開放平臺「中油主產品牌價」 https://data.gov.tw/dataset/6339
"""
import json, sys, urllib.request, xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

URL = 'https://vipmbr.cpc.com.tw/CPCSTN/ListPriceWebService.asmx/getCPCMainProdListPrice_XML'
OUT = Path(__file__).resolve().parent.parent / 'fuel-prices.json'
PRODUCTS = {'92無鉛汽油': '92', '95無鉛汽油': '95', '98無鉛汽油': '98', '超級柴油': 'diesel'}
KEEP = 160  # about three years of weekly changes


def local(tag):
    return tag.rsplit('}', 1)[-1]


def parse(xml_text):
    root = ET.fromstring(xml_text)
    if local(root.tag) == 'string' and root.text and '<' in root.text:  # SOAP-style wrapped payload
        root = ET.fromstring(root.text)
    prices, dates = {}, set()
    for table in root.iter():
        if local(table.tag) != 'Table':
            continue
        row = {local(c.tag): (c.text or '').strip() for c in table}
        key = PRODUCTS.get(row.get('產品名稱', '').replace(' ', ''))
        if not key or '自營站' not in row.get('交貨地點', ''):
            continue
        prices[key] = round(float(row['參考牌價_金額']), 2)
        dates.add(row.get('牌價生效日期', ''))
    if not {'92', '95', '98'} <= prices.keys():
        raise ValueError(f'gasoline prices missing, got {prices}')
    roc = max(d for d in dates if d.isdigit())
    effective = f'{int(roc[:-4]) + 1911:04d}-{roc[-4:-2]}-{roc[-2:]}'
    return effective, prices


def main():
    req = urllib.request.Request(URL, headers={'User-Agent': 'willy-g7-garage-web fuel price updater'})
    with urllib.request.urlopen(req, timeout=60) as r:
        effective, prices = parse(r.read().decode('utf-8'))
    data = json.loads(OUT.read_text('utf-8')) if OUT.exists() else {}
    history = [h for h in data.get('history', []) if h.get('effective') != effective]
    old = next((h for h in data.get('history', []) if h.get('effective') == effective), None)
    if old and old.get('prices') == prices:
        print(f'unchanged: {effective} {prices}')
        return
    history.insert(0, {'effective': effective, 'prices': prices})
    history.sort(key=lambda h: h['effective'], reverse=True)
    data = {
        'source': '台灣中油 主產品牌價（中油自營站，元／公升）',
        'sourceUrl': 'https://data.gov.tw/dataset/6339',
        'updatedAt': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        'history': history[:KEEP],
    }
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', 'utf-8')
    print(f'updated: {effective} {prices}')


if __name__ == '__main__':
    try:
        main()
    except Exception as e:  # keep the last good file; fail the run so it shows in Actions
        print(f'error: {e}', file=sys.stderr)
        sys.exit(1)
