"""Diagnostic script to understand GCM ripples in single-category condition.

This script visualizes how GCM's threshold parameter creates quantization
effects that appear as ripples in the a priori density plots.
"""

import numpy as np
import matplotlib.pyplot as plt
from pathlib import Path
import json

from modeling_utils import load_experiment_config, prepare_stimuli_for_models
import gcm_singlecat


def diagnose_gcm_ripples(experiment='exp3_cond1', output_dir='single_cat_diag_data/modeling/diagnostics'):
    """Visualize how GCM threshold creates ripples in probability predictions.
    
    This diagnostic helps understand the 'cyclic ripples' observed in GCM
    a priori density plots for single-category learning.
    """
    print(f"\nDiagnosing GCM ripples for {experiment}...")
    
    # Load data
    config = load_experiment_config(experiment)
    stim_data = prepare_stimuli_for_models(experiment)
    
    # Get X and Y items
    x_indices = [i for i, id in enumerate(stim_data['test_ids']) if id.startswith('X')]
    y_indices = [i for i, id in enumerate(stim_data['test_ids']) if id.startswith('Y')]
    
    x_items = stim_data['test_stimuli'][x_indices]
    y_items = stim_data['test_stimuli'][y_indices]
    
    # Fixed GCM parameters (vary only threshold)
    c = 2.0
    r = 1  # city-block
    phi = 2.0
    w1, w2 = 0.5, 0.5
    
    # Build GCM params
    gcm_params = gcm_singlecat.build_params(stim_data['train_stimuli'].shape[1], w1, w2)
    
    # Sweep threshold from 0.01 to 20
    thresholds = np.linspace(0.01, 20, 500)
    
    # Store predictions for each item
    x_probs = np.zeros((len(x_items), len(thresholds)))
    y_probs = np.zeros((len(y_items), len(thresholds)))
    
    # Also store activations (before threshold)
    x_activations = np.zeros(len(x_items))
    y_activations = np.zeros(len(y_items))
    
    print("Computing activations and probabilities...")
    
    # First, compute raw activations (without threshold)
    for i, x_item in enumerate(x_items):
        activation = gcm_singlecat.compute_activation(
            gcm_params, x_item.reshape(1, -1), 
            stim_data['train_stimuli'], c, r, phi
        )[0]
        x_activations[i] = activation
    
    for i, y_item in enumerate(y_items):
        activation = gcm_singlecat.compute_activation(
            gcm_params, y_item.reshape(1, -1),
            stim_data['train_stimuli'], c, r, phi
        )[0]
        y_activations[i] = activation
    
    # Now compute probabilities for each threshold
    for t_idx, threshold in enumerate(thresholds):
        x_probs[:, t_idx] = gcm_singlecat.response(
            gcm_params, x_items, stim_data['train_stimuli'],
            c, r, phi, threshold
        )
        y_probs[:, t_idx] = gcm_singlecat.response(
            gcm_params, y_items, stim_data['train_stimuli'],
            c, r, phi, threshold
        )
    
    # Create output directory
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    
    # ========================================================================
    # FIGURE 1: Activation values for each item
    # ========================================================================
    fig, ax = plt.subplots(figsize=(10, 6))
    
    x_positions = np.arange(len(x_items))
    y_positions = np.arange(len(y_items))
    
    ax.bar(x_positions - 0.2, x_activations, width=0.4, 
           label='X items (on diagonal)', color='blue', alpha=0.7, edgecolor='black')
    ax.bar(y_positions + 0.2, y_activations, width=0.4,
           label='Y items (parallel diagonal)', color='red', alpha=0.7, edgecolor='black')
    
    ax.set_xlabel('Item Index', fontsize=12)
    ax.set_ylabel('Activation (sum of similarities)', fontsize=12)
    ax.set_title(f'GCM Activation Values\n(c={c}, r={r}, phi={phi}, w1={w1})', fontsize=14)
    ax.legend(fontsize=11)
    ax.grid(True, alpha=0.3, axis='y')
    
    plt.tight_layout()
    fig.savefig(output_path / 'gcm_activations.pdf', bbox_inches='tight')
    fig.savefig(output_path / 'gcm_activations.png', dpi=300, bbox_inches='tight')
    plt.close()
    
    print(f"X item activations: min={x_activations.min():.3f}, max={x_activations.max():.3f}, mean={x_activations.mean():.3f}")
    print(f"Y item activations: min={y_activations.min():.3f}, max={y_activations.max():.3f}, mean={y_activations.mean():.3f}")
    
    # ========================================================================
    # FIGURE 2: Probability as function of threshold (individual items)
    # ========================================================================
    fig, axes = plt.subplots(2, 1, figsize=(12, 10))
    
    # X items
    for i in range(len(x_items)):
        axes[0].plot(thresholds, x_probs[i, :], label=f'X{i+1}', linewidth=2, alpha=0.7)
    
    axes[0].axhline(y=0.5, color='black', linestyle='--', linewidth=1, alpha=0.5)
    axes[0].set_xlabel('Threshold', fontsize=12)
    axes[0].set_ylabel('P(Category A)', fontsize=12)
    axes[0].set_title('X Items: Probability vs Threshold', fontsize=14)
    axes[0].legend(fontsize=9, ncol=2)
    axes[0].grid(True, alpha=0.3)
    axes[0].set_ylim(-0.05, 1.05)
    
    # Y items
    for i in range(len(y_items)):
        axes[1].plot(thresholds, y_probs[i, :], label=f'Y{i+1}', linewidth=2, alpha=0.7)
    
    axes[1].axhline(y=0.5, color='black', linestyle='--', linewidth=1, alpha=0.5)
    axes[1].set_xlabel('Threshold', fontsize=12)
    axes[1].set_ylabel('P(Category A)', fontsize=12)
    axes[1].set_title('Y Items: Probability vs Threshold', fontsize=14)
    axes[1].legend(fontsize=9, ncol=2)
    axes[1].grid(True, alpha=0.3)
    axes[1].set_ylim(-0.05, 1.05)
    
    plt.tight_layout()
    fig.savefig(output_path / 'gcm_threshold_sweep.pdf', bbox_inches='tight')
    fig.savefig(output_path / 'gcm_threshold_sweep.png', dpi=300, bbox_inches='tight')
    plt.close()
    
    # ========================================================================
    # FIGURE 3: Average X-Y difference as function of threshold
    # ========================================================================
    fig, ax = plt.subplots(figsize=(10, 6))
    
    x_mean = x_probs.mean(axis=0)
    y_mean = y_probs.mean(axis=0)
    diff = x_mean - y_mean
    
    ax.plot(thresholds, diff, linewidth=2, color='purple')
    ax.axhline(y=0, color='black', linestyle='--', linewidth=1, alpha=0.5)
    ax.fill_between(thresholds, 0, diff, where=(diff > 0), alpha=0.3, color='blue', label='X > Y')
    ax.fill_between(thresholds, 0, diff, where=(diff < 0), alpha=0.3, color='red', label='Y > X')
    
    ax.set_xlabel('Threshold', fontsize=12)
    ax.set_ylabel('P(X items) - P(Y items)', fontsize=12)
    ax.set_title('GCM X-Y Difference vs Threshold\n(Shows quantization effects)', fontsize=14)
    ax.legend(fontsize=11)
    ax.grid(True, alpha=0.3)
    
    plt.tight_layout()
    fig.savefig(output_path / 'gcm_xvsy_threshold.pdf', bbox_inches='tight')
    fig.savefig(output_path / 'gcm_xvsy_threshold.png', dpi=300, bbox_inches='tight')
    plt.close()
    
    # ========================================================================
    # FIGURE 4: Histogram of differences across threshold space
    # ========================================================================
    fig, ax = plt.subplots(figsize=(10, 6))
    
    ax.hist(diff, bins=50, color='purple', alpha=0.7, edgecolor='black')
    ax.axvline(x=0, color='black', linestyle='--', linewidth=2)
    ax.axvline(x=diff.mean(), color='red', linestyle='-', linewidth=2, 
               label=f'Mean = {diff.mean():.4f}')
    
    ax.set_xlabel('X-Y Difference', fontsize=12)
    ax.set_ylabel('Frequency (across threshold values)', fontsize=12)
    ax.set_title('Distribution of X-Y Differences\n(This is what creates ripples in density plots)', fontsize=14)
    ax.legend(fontsize=11)
    ax.grid(True, alpha=0.3, axis='y')
    
    plt.tight_layout()
    fig.savefig(output_path / 'gcm_difference_distribution.pdf', bbox_inches='tight')
    fig.savefig(output_path / 'gcm_difference_distribution.png', dpi=300, bbox_inches='tight')
    plt.close()
    
    # ========================================================================
    # Save summary statistics
    # ========================================================================
    summary = {
        'experiment': experiment,
        'gcm_parameters': {
            'c': float(c),
            'r': int(r),
            'phi': float(phi),
            'w1': float(w1),
            'w2': float(w2)
        },
        'activations': {
            'x_items': {
                'values': x_activations.tolist(),
                'min': float(x_activations.min()),
                'max': float(x_activations.max()),
                'mean': float(x_activations.mean()),
                'std': float(x_activations.std())
            },
            'y_items': {
                'values': y_activations.tolist(),
                'min': float(y_activations.min()),
                'max': float(y_activations.max()),
                'mean': float(y_activations.mean()),
                'std': float(y_activations.std())
            }
        },
        'threshold_sweep': {
            'threshold_range': [float(thresholds.min()), float(thresholds.max())],
            'n_thresholds': len(thresholds),
            'x_y_difference': {
                'min': float(diff.min()),
                'max': float(diff.max()),
                'mean': float(diff.mean()),
                'std': float(diff.std())
            }
        },
        'interpretation': {
            'quantization_explanation': (
                "The 'ripples' in GCM density plots occur because: "
                "(1) Each item has a fixed activation value (sum of similarities to exemplars). "
                "(2) As threshold varies, probability jumps from 0 to 1 when activation crosses threshold. "
                "(3) Different items cross threshold at different points. "
                "(4) When aggregating across many threshold values, these discrete jumps create ripples. "
                "(5) The ripples are most visible at extreme parameter values where transitions are sharpest."
            ),
            'x_vs_y_pattern': (
                f"X items have mean activation {x_activations.mean():.3f}, "
                f"Y items have mean activation {y_activations.mean():.3f}. "
                f"The difference is {x_activations.mean() - y_activations.mean():.3f}, "
                "which is small because both are approximately equidistant from the A diagonal "
                "under city-block distance."
            )
        }
    }
    
    with open(output_path / 'gcm_ripple_analysis.json', 'w') as f:
        json.dump(summary, f, indent=2)
    
    print(f"\nDiagnostic complete! Results saved to: {output_dir}")
    print(f"\nKey insight:")
    print(f"  - X items have activation: {x_activations.mean():.3f} ± {x_activations.std():.3f}")
    print(f"  - Y items have activation: {y_activations.mean():.3f} ± {y_activations.std():.3f}")
    print(f"  - Difference: {x_activations.mean() - y_activations.mean():.3f}")
    print(f"  - As threshold sweeps 0.01→20, X-Y difference ranges from {diff.min():.3f} to {diff.max():.3f}")
    print(f"  - Mean X-Y difference across all thresholds: {diff.mean():.4f}")
    print(f"\nThe ripples occur because probability transitions are discrete (step functions)")
    print(f"at each item's activation value. Aggregating across many thresholds creates the ripple pattern.")


if __name__ == '__main__':
    diagnose_gcm_ripples()
