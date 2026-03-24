#!/usr/bin/env python3
"""Calculate shipping billing weight and surcharge based on express freight rules."""

import math
import sys
import yaml
import unicodedata
from itertools import combinations


def dwidth(s: str) -> int:
    """Display width accounting for wide (CJK) characters."""
    return sum(2 if unicodedata.east_asian_width(c) in ('W', 'F') else 1 for c in s)


def pad(s: str, width: int) -> str:
    """Right-pad string to target display width."""
    return s + ' ' * (width - dwidth(s))


def volumetric_weight(length_cm: float, width_cm: float, height_cm: float) -> float:
    """体积重量 = 长*宽*高 / 6000"""
    return length_cm * width_cm * height_cm / 6000.0


def round_continued_weight(weight_kg: float) -> float:
    """Round weight > 20kg using 0.5kg unit rule.
    <0.5 remainder -> round up to 0.5, >=0.5 -> round up to next 1kg.
    e.g. 20.1 -> 20.5, 20.6 -> 21.0
    """
    if weight_kg <= 20:
        return weight_kg
    continued = weight_kg - 20
    frac = continued - int(continued)
    if math.isclose(frac, 0.0, abs_tol=1e-9):
        return weight_kg
    elif frac <= 0.5:
        return 20 + int(continued) + 0.5
    else:
        return 20 + int(continued) + 1.0


def is_overweight_oversized(weight_kg: float, length_cm: float, width_cm: float, height_cm: float) -> bool:
    """Check if a single piece qualifies as overweight/oversized.
    Conditions: 300kg < single <= 1000kg; OR 3.1m < longest side <= 4m;
    OR 5.5m < sum of three sides <= 6.3m
    """
    longest = max(length_cm, width_cm, height_cm)
    three_side_sum = length_cm + width_cm + height_cm
    if 300 < weight_kg <= 1000:
        return True
    if 310 < longest <= 400:
        return True
    if 550 < three_side_sum <= 630:
        return True
    return False


def calculate_surcharge(total_billing_weight: float, has_oversized: bool) -> float:
    """Calculate overweight/oversized surcharge.
    Surcharge = billing_weight * 0.2, min 20, max 500.
    """
    if not has_oversized:
        return 0.0
    surcharge = total_billing_weight * 0.2
    return max(20.0, min(surcharge, 500.0))


def calculate_total_billing_weight(pieces: list[dict]) -> dict:
    """
    pieces: list of {'weight_kg': float, 'length_cm': float, 'width_cm': float, 'height_cm': float}
    Returns: dict with details
    """
    total_actual = 0.0
    total_volumetric = 0.0
    total_billing = 0.0
    has_oversized = False
    details = []

    for i, p in enumerate(pieces, 1):
        w = p['weight_kg']
        l, wd, h = p['length_cm'], p['width_cm'], p['height_cm']
        vol_w = volumetric_weight(l, wd, h)
        volume_m3 = l * wd * h / 1_000_000
        billing = round_continued_weight(max(w, vol_w))
        oversized = is_overweight_oversized(w, l, wd, h)
        if oversized:
            has_oversized = True

        total_actual += w
        total_volumetric += vol_w

        details.append({
            'piece': i,
            'name': p.get('name', ''),
            'actual_weight': round(w, 2),
            'volume_m3': round(volume_m3, 4),
            'volumetric_weight': round(vol_w, 2),
            'billing_weight': round(billing, 2),
            'oversized': oversized,
        })

    total_billing = round_continued_weight(max(total_actual, total_volumetric))
    surcharge = calculate_surcharge(total_billing, has_oversized)

    return {
        'pieces': details,
        'total_actual_weight': round(total_actual, 2),
        'total_volumetric_weight': round(total_volumetric, 2),
        'total_billing_weight': round(total_billing, 2),
        'has_oversized': has_oversized,
        'surcharge': round(surcharge, 2),
    }


def batch_billing(pieces: list[dict]) -> dict:
    """Calculate billing weight for a single batch of pieces."""
    total_actual = sum(p['weight_kg'] for p in pieces)
    total_volumetric = sum(
        volumetric_weight(p['length_cm'], p['width_cm'], p['height_cm']) for p in pieces
    )
    billing = round_continued_weight(max(total_actual, total_volumetric))
    has_oversized = any(
        is_overweight_oversized(p['weight_kg'], p['length_cm'], p['width_cm'], p['height_cm'])
        for p in pieces
    )
    surcharge = calculate_surcharge(billing, has_oversized)
    return {
        'billing': billing,
        'surcharge': surcharge,
        'actual': round(total_actual, 2),
        'volumetric': round(total_volumetric, 2),
    }


def all_partitions(items: list):
    """Generate all set partitions of items (Bell number)."""
    if len(items) == 0:
        yield []
        return
    first = items[0]
    for rest_partition in all_partitions(items[1:]):
        # first forms a new group
        yield [[first]] + rest_partition
        # first joins each existing group
        for i in range(len(rest_partition)):
            yield rest_partition[:i] + [[first] + rest_partition[i]] + rest_partition[i + 1:]


def find_optimal_batches(pieces: list[dict], pricing=None) -> list[list[dict]]:
    """Find the partition of pieces that minimizes total price + surcharge.
    Falls back to single batch when n > 10 (Bell number too large).
    """
    n = len(pieces)
    if n <= 1:
        return [pieces]

    if n > 10:
        return [pieces]

    def batch_cost(batch):
        info = batch_billing(batch)
        price = calculate_price(info['billing'], pricing)['total'] if pricing else info['billing']
        return price + info['surcharge']

    best_cost = float('inf')
    best_partition = [pieces]

    for partition in all_partitions(pieces):
        total_cost = sum(batch_cost(g) for g in partition)
        if total_cost < best_cost:
            best_cost = total_cost
            best_partition = partition

    return best_partition


def interactive_input() -> list[dict]:
    """Read pieces interactively from stdin."""
    pieces = []
    n = int(input("请输入货物件数: "))
    for i in range(1, n + 1):
        print(f"\n--- 第 {i} 件 ---")
        w = float(input("  实际重量(kg): "))
        l = float(input("  长(cm): "))
        wd = float(input("  宽(cm): "))
        h = float(input("  高(cm): "))
        pieces.append({'name': f'第{i}件', 'weight_kg': w, 'length_cm': l, 'width_cm': wd, 'height_cm': h})
    return pieces


def load_yaml(filepath: str):
    """Load pieces and pricing from a YAML file.
    Expected format:
      pricing:
        first_weight_limit: 20
        first_weight_price: 86
        tiers:
          - weight_to: 60
            price_per_kg: 3.3
          - price_per_kg: 2.5
      items:
        - name: box1
          weight_kg: 15
          length_cm: 60
          width_cm: 40
          height_cm: 30
    """
    with open(filepath, 'r') as f:
        data = yaml.safe_load(f)

    pricing = data.get('pricing')
    items_data = data.get('items')
    if items_data is None and isinstance(data, list):
        items_data = data
        pricing = None
    if not isinstance(items_data, list):
        print("错误: YAML 文件应包含 items 列表")
        sys.exit(1)

    pieces = []
    for item in items_data:
        p = {
            'name': item.get('name', ''),
            'weight_kg': float(item['weight_kg']),
            'length_cm': float(item['length_cm']),
            'width_cm': float(item['width_cm']),
            'height_cm': float(item['height_cm']),
        }
        pieces.append(p)

    return pieces, pricing


def calculate_price(billing_weight: float, pricing: dict) -> dict:
    """Calculate price based on billing weight and pricing tiers.
    pricing format:
      first_weight_limit: 20
      first_weight_price: 86
      tiers:
        - weight_to: 60    # covers up to this total weight
          price_per_kg: 3.3
        - price_per_kg: 2.5  # no weight_to = unlimited upper bound
    """
    limit = pricing['first_weight_limit']
    first_price = pricing['first_weight_price']

    if billing_weight <= limit:
        return {'first': first_price, 'continued': 0.0, 'total': first_price}

    remaining = billing_weight - limit
    continued_price = 0.0
    prev_to = limit

    for tier in pricing['tiers']:
        weight_to = tier.get('weight_to')
        rate = tier['price_per_kg']

        if weight_to is not None:
            tier_kg = weight_to - prev_to
            if remaining <= tier_kg:
                continued_price += remaining * rate
                remaining = 0
                break
            else:
                continued_price += tier_kg * rate
                remaining -= tier_kg
            prev_to = weight_to
        else:
            continued_price += remaining * rate
            remaining = 0
            break

    return {'first': first_price, 'continued': round(continued_price, 2), 'total': round(first_price + continued_price, 2)}


def main():
    pricing = None
    if len(sys.argv) > 1 and sys.argv[1] == '-f':
        if len(sys.argv) < 3:
            print("用法: python3 calculate_weight.py -f <yaml文件>")
            sys.exit(1)
        pieces, pricing = load_yaml(sys.argv[2])
    elif len(sys.argv) > 1:
        args = sys.argv[1:]
        if len(args) % 5 != 0:
            print("用法: python3 calculate_weight.py [名称 重量(kg) 长(cm) 宽(cm) 高(cm)] ...")
            print("示例: python3 calculate_weight.py 纸箱1 15 60 40 30 纸箱2 25 80 50 40")
            sys.exit(1)
        pieces = []
        for i in range(0, len(args), 5):
            pieces.append({
                'name': args[i],
                'weight_kg': float(args[i + 1]),
                'length_cm': float(args[i + 2]),
                'width_cm': float(args[i + 3]),
                'height_cm': float(args[i + 4]),
            })
    else:
        pieces = interactive_input()

    result = calculate_total_billing_weight(pieces)

    has_tag = any(d['oversized'] for d in result['pieces'])
    headers = ['件号', '名称', '实际重量(kg)', '体积(m³)', '体积重量(kg)', '计费重量(kg)']
    if pricing:
        headers.append('单件运费')
    if has_tag:
        headers.append('备注')
    rows = []
    total_vol = 0.0
    for d in result['pieces']:
        total_vol += d['volume_m3']
        row = [
            str(d['piece']),
            d['name'] or '-',
            f"{d['actual_weight']:.2f}",
            f"{d['volume_m3']:.4f}",
            f"{d['volumetric_weight']:.2f}",
            f"{d['billing_weight']:.2f}",
        ]
        if pricing:
            pp = calculate_price(d['billing_weight'], pricing)
            row.append(f"{pp['total']:.2f}")
        if has_tag:
            row.append("超长超重" if d['oversized'] else "")
        rows.append(row)

    widths = [max(dwidth(h), *(dwidth(r[i]) for r in rows)) for i, h in enumerate(headers)]
    sep = '+-' + '-+-'.join('-' * w for w in widths) + '-+'
    hdr = '| ' + ' | '.join(pad(h, w) for h, w in zip(headers, widths)) + ' |'

    print("\n" + sep)
    print(hdr)
    print(sep)
    for r in rows:
        print('| ' + ' | '.join(pad(v, w) for v, w in zip(r, widths)) + ' |')
    print(sep)

    print(f"\n  总实际重量:   {result['total_actual_weight']:.2f} kg")
    print(f"  总体积:       {total_vol:.4f} m³")
    print(f"  总体积重量:   {result['total_volumetric_weight']:.2f} kg")
    print(f"  总计费重量:   {result['total_billing_weight']:.2f} kg")
    if result['has_oversized']:
        print(f"  超长超重附加费: {result['surcharge']:.2f} 元")
    if pricing:
        p = calculate_price(result['total_billing_weight'], pricing)
        print(f"  运费: {p['total']:.2f} 元 (首重 {p['first']:.2f} + 续重 {p['continued']:.2f})")

    if pricing and len(pieces) > 1:
        print("\n" + "=" * 50)
        print("  最优批次方案")
        print("=" * 50)

        optimal = find_optimal_batches(pieces, pricing)

        total_opt_price = 0.0

        for bi, batch in enumerate(optimal, 1):
            info = batch_billing(batch)
            names = ', '.join(p.get('name', f'第{i}件') for i, p in enumerate(batch, 1))
            print(f"\n  批次{bi}: {names}")
            print(f"    实际重量: {info['actual']:.2f} kg, 体积重量: {info['volumetric']:.2f} kg, "
                  f"计费重量: {info['billing']:.2f} kg", end='')
            if info['surcharge'] > 0:
                print(f", 附加费: {info['surcharge']:.2f} 元")
            else:
                print()
            bp = calculate_price(info['billing'], pricing)
            print(f"    运费: {bp['total']:.2f} 元 (首重 {bp['first']:.2f} + 续重 {bp['continued']:.2f})")
            total_opt_price += bp['total']

        single_price = calculate_price(result['total_billing_weight'], pricing)['total']
        print(f"\n  最优总运费:     {total_opt_price:.2f} 元")
        print(f"  单批次运费:     {single_price:.2f} 元")
        if total_opt_price < single_price:
            print(f"  节省: {single_price - total_opt_price:.2f} 元")
        else:
            print("  单批次即为最优方案")


if __name__ == '__main__':
    main()
