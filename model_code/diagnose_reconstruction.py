"""Measure reconstruction error directly for X and Y items."""

import numpy as np
import sys
sys.path.append('model_code')
import diva_singlecat

# Training data (Condition 1)
dataA = np.array([
    [.250, .050], 
    [.325, .125],
    [.400, .200], 
    [.475, .275],
    [.550, .350], 
    [.625, .425],
    [.700, .500]
])

# Test data
dataX = np.array([
    [.8, .7], [.9, .8], [1.0, .9],
    [.9, .7], [1.0, .8],
    [1.0, .7]
])

dataY = np.array([
    [.7, .8], [.8, .9], [.9, 1.0],
    [.7, .9], [.8, 1.0],
    [.7, 1.0]
])

print("=" * 80)
print("DIRECT RECONSTRUCTION ERROR MEASUREMENT")
print("=" * 80)

# Train multiple autoencoders with different parameters
configs = [
    {'n_hid': 4, 'lr': 0.15, 'wr': 1.0, 'beta': 0},
    {'n_hid': 3, 'lr': 0.2, 'wr': 1.5, 'beta': 0},
    {'n_hid': 6, 'lr': 0.1, 'wr': 0.5, 'beta': 2},
]

for cfg_idx, cfg_params in enumerate(configs):
    print(f"\n{'='*80}")
    print(f"CONFIG {cfg_idx + 1}: {cfg_params}")
    print(f"{'='*80}")
    
    # Train autoencoder
    rng = np.random.default_rng(42 + cfg_idx)
    cfg = {**diva_singlecat.DEFAULTS, **cfg_params}
    
    iw, ow = diva_singlecat.get_wts(2, cfg['n_hid'], rng, cfg['wr'], 0.0, 'uniform')
    params = {'iw': iw, 'ow': ow}
    
    # Encode and train
    x_train = diva_singlecat.encode(dataA, 'pm1')
    for epoch in range(32):
        order = rng.permutation(len(dataA))
        for idx in order:
            diva_singlecat.trial(params, x_train[idx], cfg)
    
    # Test reconstruction error
    print("\nRECONSTRUCTION ERRORS (SSE):")
    
    print("\nTraining items (A):")
    a_sses = []
    for i, item in enumerate(dataA):
        x = diva_singlecat.encode(item, 'pm1')
        sse = diva_singlecat.compute_sse(params, x, cfg)
        a_sses.append(sse)
        print(f"  A{i+1} {item}: SSE = {sse:.6f}")
    
    print("\nX items (on diagonal):")
    x_sses = []
    for i, item in enumerate(dataX):
        x = diva_singlecat.encode(item, 'pm1')
        sse = diva_singlecat.compute_sse(params, x, cfg)
        x_sses.append(sse)
        print(f"  X{i+1} {item}: SSE = {sse:.6f}")
    
    print("\nY items (parallel):")
    y_sses = []
    for i, item in enumerate(dataY):
        x = diva_singlecat.encode(item, 'pm1')
        sse = diva_singlecat.compute_sse(params, x, cfg)
        y_sses.append(sse)
        print(f"  Y{i+1} {item}: SSE = {sse:.6f}")
    
    print(f"\nMEAN SSE:")
    print(f"  A items: {np.mean(a_sses):.6f}")
    print(f"  X items: {np.mean(x_sses):.6f}")
    print(f"  Y items: {np.mean(y_sses):.6f}")
    print(f"  Difference (X - Y): {np.mean(x_sses) - np.mean(y_sses):.6f}")
    
    if np.mean(x_sses) < np.mean(y_sses):
        print("  ✓ X items better reconstructed (as expected)")
    else:
        print("  ✗ Y items better reconstructed (UNEXPECTED!)")

print("\n" + "=" * 80)
