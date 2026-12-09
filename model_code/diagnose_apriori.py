"""Diagnostic script to understand DIVA single-category predictions."""

import numpy as np
import json
from pathlib import Path

# Load the a priori results
with open('single_cat_diag_data/modeling/apriori/apriori_diva.json', 'r') as f:
    diva_results = json.load(f)

# Extract predictions for X and Y items (handle both 'predictions' and 'results' keys)
if 'predictions' in diva_results:
    predictions = diva_results['predictions']
elif 'results' in diva_results:
    predictions = diva_results['results']
else:
    raise KeyError(f"Expected 'predictions' or 'results' key, found: {list(diva_results.keys())}")

# Group by item type
x_preds = [p for p in predictions if p['item_id'].startswith('X')]
y_preds = [p for p in predictions if p['item_id'].startswith('Y')]
a_preds = [p for p in predictions if p['item_id'].startswith('A')]

# For each item, compute mean P(A) across all parameter sets
x_items = {}
for pred in x_preds:
    item = pred['item_id']
    if item not in x_items:
        x_items[item] = []
    x_items[item].append(pred['p_cat1'])  # P(A)

y_items = {}
for pred in y_preds:
    item = pred['item_id']
    if item not in y_items:
        y_items[item] = []
    y_items[item].append(pred['p_cat1'])

a_items = {}
for pred in a_preds:
    item = pred['item_id']
    if item not in a_items:
        a_items[item] = []
    a_items[item].append(pred['p_cat1'])

# Print item-by-item breakdown
print("=" * 80)
print("DIVA SINGLE-CATEGORY PREDICTIONS (Condition 1)")
print("=" * 80)

print("\nTRAINING ITEMS (A):")
for item in sorted(a_items.keys()):
    mean_p = np.mean(a_items[item])
    std_p = np.std(a_items[item])
    print(f"  {item}: P(A) = {mean_p:.3f} ± {std_p:.3f}")

print("\nX ITEMS (on A diagonal):")
for item in sorted(x_items.keys()):
    mean_p = np.mean(x_items[item])
    std_p = np.std(x_items[item])
    print(f"  {item}: P(A) = {mean_p:.3f} ± {std_p:.3f}")

print("\nY ITEMS (parallel diagonal):")
for item in sorted(y_items.keys()):
    mean_p = np.mean(y_items[item])
    std_p = np.std(y_items[item])
    print(f"  {item}: P(A) = {mean_p:.3f} ± {std_p:.3f}")

# Overall means
print(f"\nOVERALL MEANS:")
print(f"  A items: {np.mean([np.mean(v) for v in a_items.values()]):.3f}")
print(f"  X items: {np.mean([np.mean(v) for v in x_items.values()]):.3f}")
print(f"  Y items: {np.mean([np.mean(v) for v in y_items.values()]):.3f}")
print(f"  Difference (X - Y): {np.mean([np.mean(v) for v in x_items.values()]) - np.mean([np.mean(v) for v in y_items.values()]):.3f}")

print("\n" + "=" * 80)
