"""Check the structure of apriori_diva.json to debug the issue."""

import json
from pathlib import Path

json_path = Path('single_cat_diag_data/modeling/apriori/apriori_diva.json')

if json_path.exists():
    with open(json_path, 'r') as f:
        data = json.load(f)
    
    print("=" * 80)
    print("JSON FILE STRUCTURE")
    print("=" * 80)
    print(f"\nTop-level keys: {list(data.keys())}")
    
    for key in data.keys():
        if isinstance(data[key], list):
            print(f"\n{key}: list with {len(data[key])} items")
            if len(data[key]) > 0:
                print(f"  First item keys: {list(data[key][0].keys())}")
                print(f"  First item sample: {data[key][0]}")
        elif isinstance(data[key], dict):
            print(f"\n{key}: dict with keys {list(data[key].keys())}")
        else:
            print(f"\n{key}: {type(data[key]).__name__} = {data[key]}")
    
    print("\n" + "=" * 80)
else:
    print(f"File not found: {json_path}")
    print("Please run: python model_code/run_apriori.py --experiment exp3_cond1 --model diva")
