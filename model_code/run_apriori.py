"""A priori simulations: explore model behavior across parameter space.

For each model (DIVA, GCM), samples parameter space and generates
predictions to show the model's behavioral repertoire before seeing
human data.

Usage:
    python run_apriori.py --experiment exp3 --model diva --n_samples 500
    python run_apriori.py --experiment exp2 --model gcm --grid
"""

import numpy as np
import argparse
from pathlib import Path
import matplotlib.pyplot as plt
import seaborn as sns
from tqdm import tqdm

from modeling_utils import (
    load_experiment_config,
    prepare_stimuli_for_models,
    save_results
)
import diva
import gcm
import diva_singlecat
import gcm_singlecat


# ============================================================================
# PARAMETER SPACE DEFINITIONS
# ============================================================================

DIVA_PARAM_SPACE = {
    'n_hid': [2, 3, 4, 5, 6, 8],
    'lr': [0.05, 0.1, 0.15, 0.2, 0.25, 0.3],
    'wr': [0.5, 1.0, 1.5, 2.0],
    'beta': [0, 1, 2, 3, 5]
}

DIVA_SINGLECAT_PARAM_SPACE = {
    'n_hid': [2, 3, 4, 5, 6, 8],
    'lr': [0.05, 0.1, 0.15, 0.2, 0.25, 0.3],
    'wr': [0.5, 1.0, 1.5, 2.0],
    'beta': [0, 1, 2, 3, 5],
    'threshold': [0.01, 0.05, 0.1, 0.2, 0.5, 1.0]  # SSE threshold
}

GCM_PARAM_SPACE = {
    'c': [0.5, 1, 2, 4, 6, 8, 10],
    'r': [1],  # City-block for separable dimensions
    'phi': [0.5, 1, 2, 4, 6, 8, 10],
    'w1': np.linspace(0.1, 0.9, 9),  # Attention to feature 1
    # w2 = 1 - w1 (attention weights sum to 1)
}

GCM_SINGLECAT_PARAM_SPACE = {
    'c': [0.5, 1, 2, 4, 6, 8, 10],
    'r': [1],  # City-block
    'phi': [0.5, 1, 2, 4, 6, 8, 10],
    'w1': np.linspace(0.1, 0.9, 9),
    'threshold': [0.5, 1.0, 2.0, 5.0, 10.0, 20.0]  # Activation threshold
}


# ============================================================================
# PARAMETER SAMPLING
# ============================================================================

def sample_diva_params(n_samples, rng, single_category=False):
    """Random sampling from DIVA parameter space.
    
    Args:
        n_samples: number of parameter sets to sample
        rng: numpy random generator
        single_category: if True, sample from single-category param space
    
    Returns:
        list of dicts, each containing one parameter set
    """
    param_space = DIVA_SINGLECAT_PARAM_SPACE if single_category else DIVA_PARAM_SPACE
    
    samples = []
    for _ in range(n_samples):
        params = {
            'n_hid': rng.choice(param_space['n_hid']),
            'lr': rng.choice(param_space['lr']),
            'wr': rng.choice(param_space['wr']),
            'beta': rng.choice(param_space['beta'])
        }
        if single_category:
            params['threshold'] = rng.choice(param_space['threshold'])
        samples.append(params)
    return samples


def grid_gcm_params(single_category=False):
    """Full grid over GCM parameter space.
    
    Args:
        single_category: if True, use single-category param space
    
    Returns:
        list of dicts, each containing one parameter set
    """
    param_space = GCM_SINGLECAT_PARAM_SPACE if single_category else GCM_PARAM_SPACE
    
    samples = []
    for c in param_space['c']:
        for phi in param_space['phi']:
            for w1 in param_space['w1']:
                params = {
                    'c': c,
                    'r': 1,  # Fixed city-block
                    'phi': phi,
                    'w1': w1,
                    'w2': 1 - w1
                }
                if single_category:
                    for threshold in param_space['threshold']:
                        params_with_thresh = params.copy()
                        params_with_thresh['threshold'] = threshold
                        samples.append(params_with_thresh)
                else:
                    samples.append(params)
    return samples


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def is_single_category(experiment):
    """Check if experiment uses single-category learning.
    
    Args:
        experiment: experiment name
    
    Returns:
        True if single-category (only A items in training), False otherwise
    """
    return experiment == 'exp3_cond1'


# ============================================================================
# MODEL TRAINING AND TESTING
# ============================================================================

def train_diva(train_stimuli, train_labels, cfg, rng, n_epochs=32, single_category=False):
    """Train DIVA model.
    
    Args:
        train_stimuli: (n_train, n_features) array
        train_labels: (n_train,) array of category indices
        cfg: DIVA config dict
        rng: numpy random generator
        n_epochs: number of training epochs
        single_category: if True, use single-category autoencoder
    
    Returns:
        trained parameters dict
    """
    n_feat = train_stimuli.shape[1]
    
    if single_category:
        # Single-category autoencoder
        iw, ow = diva_singlecat.get_wts(n_feat, cfg['n_hid'], rng,
                                        cfg['wr'], 0.0, cfg.get('init', 'uniform'))
        params = {'iw': iw, 'ow': ow}
        
        # Encode stimuli
        x_train = diva_singlecat.encode(train_stimuli, cfg.get('coding', 'pm1'))
        
        # Training loop (only A items)
        for epoch in range(n_epochs):
            order = rng.permutation(len(train_stimuli))
            for idx in order:
                diva_singlecat.trial(params, x_train[idx], cfg)
    else:
        # Two-category DIVA
        iw, ow = diva.get_wts(n_feat, cfg['n_hid'], 2, rng,
                              cfg['wr'], 0.0, cfg.get('init', 'uniform'))
        params = {'iw': iw, 'ow': ow}
        
        # Encode stimuli
        x_train = diva.encode(train_stimuli, cfg.get('coding', 'pm1'))
        
        # Training loop
        for epoch in range(n_epochs):
            order = rng.permutation(len(train_stimuli))
            for idx in order:
                diva.trial(params, x_train[idx], train_labels[idx], cfg)
    
    return params


def test_diva(params, test_stimuli, cfg, single_category=False):
    """Get DIVA predictions on test items.
    
    Args:
        params: trained DIVA parameters
        test_stimuli: (n_test, n_features) array
        cfg: DIVA config dict
        single_category: if True, use single-category autoencoder
    
    Returns:
        (n_test, 2) array of category probabilities
    """
    if single_category:
        x_test = diva_singlecat.encode(test_stimuli, cfg.get('coding', 'pm1'))
        probs = np.array([diva_singlecat.response(params, x, cfg) for x in x_test])
    else:
        x_test = diva.encode(test_stimuli, cfg.get('coding', 'pm1'))
        probs = np.array([diva.response(params, x, cfg) for x in x_test])
    return probs


def test_gcm(train_stimuli, train_labels, test_stimuli, params, single_category=False):
    """Get GCM predictions on test items.
    
    Args:
        train_stimuli: (n_train, n_features) array (exemplars)
        train_labels: (n_train,) array of category indices (ignored if single_category)
        test_stimuli: (n_test, n_features) array
        params: dict with c, r, phi, w1, w2, and threshold (if single_category)
        single_category: if True, use single-category GCM
    
    Returns:
        (n_test, 2) array of category probabilities
    """
    if single_category:
        # Single-category GCM
        gcm_params = gcm_singlecat.build_params(train_stimuli.shape[1],
                                                params['w1'], params['w2'])
        probs = gcm_singlecat.response(gcm_params, test_stimuli, train_stimuli,
                                       params['c'], params['r'], params['phi'],
                                       params['threshold'])
    else:
        # Two-category GCM
        n_cat = 2
        exemplar_labels = np.eye(n_cat)[train_labels]
        
        gcm_params = gcm.build_params(train_stimuli.shape[1], exemplar_labels)
        gcm_params['attention_weights'] = np.array([[params['w1'], params['w2']]])
        
        probs = gcm.response(gcm_params, test_stimuli, train_stimuli,
                            params['c'], params['r'], params['phi'])
    
    return probs


# ============================================================================
# A PRIORI SIMULATION
# ============================================================================

def run_apriori_diva(experiment, n_samples=500, n_reps=10, seed=42):
    """Run a priori DIVA simulations.
    
    Args:
        experiment: 'exp2', 'exp3', 'exp3_cond1', or 'exp3_cond2'
        n_samples: number of parameter sets to sample
        n_reps: number of replications per parameter set (DIVA is stochastic)
        seed: random seed
    
    Returns:
        dict with results
    """
    rng = np.random.default_rng(seed)
    
    # Load experiment data
    config = load_experiment_config(experiment)
    stim_data = prepare_stimuli_for_models(experiment)
    
    # Check if single-category
    single_cat = is_single_category(experiment)
    
    # Sample parameters
    param_samples = sample_diva_params(n_samples, rng, single_category=single_cat)
    
    # Run simulations
    results = []
    for param_set in tqdm(param_samples, desc="DIVA parameter sets"):
        # Merge with defaults
        if single_cat:
            cfg = {**diva_singlecat.DEFAULTS, **param_set}
        else:
            cfg = {**diva.DEFAULTS, **param_set}
        
        # Run multiple replications
        rep_probs = []
        for rep in range(n_reps):
            params = train_diva(stim_data['train_stimuli'],
                              stim_data['train_labels'],
                              cfg, rng, single_category=single_cat)
            probs = test_diva(params, stim_data['test_stimuli'], cfg,
                            single_category=single_cat)
            rep_probs.append(probs)
        
        # Average across replications
        avg_probs = np.mean(rep_probs, axis=0)
        
        # Store results (convert numpy types to Python types for JSON)
        param_set_json = {k: int(v) if isinstance(v, (np.integer, np.int64)) else float(v) 
                         for k, v in param_set.items()}
        
        for i, item_id in enumerate(stim_data['test_ids']):
            results.append({
                'item_id': item_id,
                'p_cat0': float(avg_probs[i, 0]),
                'p_cat1': float(avg_probs[i, 1]),
                **param_set_json
            })
    
    return {
        'model': 'diva',
        'n_samples': n_samples,
        'n_reps': n_reps,
        'seed': seed,
        'predictions': results
    }


def run_apriori_gcm(experiment, seed=42):
    """Run a priori GCM simulations (full grid).
    
    Args:
        experiment: 'exp2', 'exp3', 'exp3_cond1', or 'exp3_cond2'
        seed: random seed (for consistency, though GCM is deterministic)
    
    Returns:
        dict with results
    """
    # Load experiment data
    config = load_experiment_config(experiment)
    stim_data = prepare_stimuli_for_models(experiment)
    
    # Check if single-category
    single_cat = is_single_category(experiment)
    
    # Get all parameter combinations
    param_samples = grid_gcm_params(single_category=single_cat)
    
    # Run simulations
    results = []
    for param_set in tqdm(param_samples, desc="GCM parameter sets"):
        probs = test_gcm(stim_data['train_stimuli'],
                        stim_data['train_labels'],
                        stim_data['test_stimuli'],
                        param_set,
                        single_category=single_cat)
        
        # Store results (convert numpy types to Python types for JSON)
        param_set_json = {k: int(v) if isinstance(v, (np.integer, np.int64)) else float(v) 
                         for k, v in param_set.items()}
        
        for i, item_id in enumerate(stim_data['test_ids']):
            results.append({
                'item_id': item_id,
                'p_cat0': float(probs[i, 0]),
                'p_cat1': float(probs[i, 1]),
                **param_set_json
            })
    
    return {
        'model': 'gcm',
        'n_samples': len(param_samples),
        'seed': seed,
        'predictions': results
    }


# ============================================================================
# VISUALIZATION
# ============================================================================

def visualize_apriori_combined(diva_results, gcm_results, experiment, output_dir,
                               autoencoder_results=None, gcm_singlecat_results=None):
    """Create Exp1-style visualization with models overlaid.
    
    Args:
        diva_results: dict from run_apriori_diva (two-channel)
        gcm_results: dict from run_apriori_gcm (two-category)
        experiment: 'exp2', 'exp3', 'exp3_cond1', or 'exp3_cond2'
        output_dir: where to save plots
        autoencoder_results: optional dict for single-channel DIVA
        gcm_singlecat_results: optional dict for single-category GCM
    
    Returns:
        dict with summary statistics for text file
    """
    import pandas as pd
    from scipy import stats
    
    config = load_experiment_config(experiment)
    critical_items = config['critical_items']
    
    # Track which models are available for filename generation
    available_models = ['gcm', 'diva']  # These are required
    if gcm_singlecat_results is not None:
        available_models.append('gcmsc')
    if autoencoder_results is not None:
        available_models.append('ae')
    
    # For exp3: compute X - Y difference score
    if experiment.startswith('exp3'):
        x_items = [i for i in critical_items if i.startswith('X')]
        y_items = [i for i in critical_items if i.startswith('Y')]
        
        # Process DIVA results
        diva_df = pd.DataFrame(diva_results['predictions'])
        single_cat = is_single_category(experiment)
        
        if single_cat:
            diva_group_cols = ['n_hid', 'lr', 'wr', 'beta', 'threshold']
        else:
            diva_group_cols = ['n_hid', 'lr', 'wr', 'beta']
        
        # Use p_cat1 (P(A)) for single-category, p_cat0 for two-category
        prob_col = 'p_cat1' if single_cat else 'p_cat0'
        
        diva_x = diva_df[diva_df['item_id'].isin(x_items)].groupby(diva_group_cols)[prob_col].mean()
        diva_y = diva_df[diva_df['item_id'].isin(y_items)].groupby(diva_group_cols)[prob_col].mean()
        diva_diff = (diva_x - diva_y).values
        
        # Process GCM results
        gcm_df = pd.DataFrame(gcm_results['predictions'])
        
        if single_cat:
            gcm_group_cols = ['c', 'phi', 'w1', 'threshold']
        else:
            gcm_group_cols = ['c', 'phi', 'w1']
        
        # Use p_cat1 (P(A)) for single-category, p_cat0 for two-category
        prob_col = 'p_cat1' if single_cat else 'p_cat0'
        
        gcm_x = gcm_df[gcm_df['item_id'].isin(x_items)].groupby(gcm_group_cols)[prob_col].mean()
        gcm_y = gcm_df[gcm_df['item_id'].isin(y_items)].groupby(gcm_group_cols)[prob_col].mean()
        gcm_diff = (gcm_x - gcm_y).values
        
        # Create smooth density curves using KDE - Exp1 style
        fig, ax = plt.subplots(figsize=(6, 6))
        
        # Set up x-axis range - wide view to match Exp1 style, but expand if data exceeds it
        data_min = min(gcm_diff.min(), diva_diff.min())
        data_max = max(gcm_diff.max(), diva_diff.max())
        x_min = min(-0.2, data_min - 0.05)
        x_max = max(0.8, data_max + 0.05)
        x_range = np.linspace(x_min, x_max, 300)
        
        # Plot all available models
        models_to_plot = []
        
        # GCM (two-category) - yellow
        gcm_kde = stats.gaussian_kde(gcm_diff)
        gcm_density = gcm_kde(x_range)
        models_to_plot.append(('GCM', gcm_density, 'yellow', 1.0))
        
        # GCM single-category - orange (if available)
        if gcm_singlecat_results is not None:
            gcm_sc_df = pd.DataFrame(gcm_singlecat_results['predictions'])
            if single_cat:
                gcm_sc_group_cols = ['c', 'phi', 'w1', 'threshold']
            else:
                gcm_sc_group_cols = ['c', 'phi', 'w1']
            prob_col = 'p_cat1' if single_cat else 'p_cat0'
            gcm_sc_x = gcm_sc_df[gcm_sc_df['item_id'].isin(x_items)].groupby(gcm_sc_group_cols)[prob_col].mean()
            gcm_sc_y = gcm_sc_df[gcm_sc_df['item_id'].isin(y_items)].groupby(gcm_sc_group_cols)[prob_col].mean()
            gcm_sc_diff = (gcm_sc_x - gcm_sc_y).values
            gcm_sc_kde = stats.gaussian_kde(gcm_sc_diff)
            gcm_sc_density = gcm_sc_kde(x_range)
            models_to_plot.append(('GCM-SC', gcm_sc_density, 'orange', 0.8))
        
        # DIVA (two-channel) - red
        diva_kde = stats.gaussian_kde(diva_diff)
        diva_density = diva_kde(x_range)
        models_to_plot.append(('DIVA', diva_density, 'red', 0.7))
        
        # Autoencoder (single-channel) - darkred (if available)
        if autoencoder_results is not None:
            ae_df = pd.DataFrame(autoencoder_results['predictions'])
            if single_cat:
                ae_group_cols = ['n_hid', 'lr', 'wr', 'beta', 'threshold']
            else:
                ae_group_cols = ['n_hid', 'lr', 'wr', 'beta']
            prob_col = 'p_cat1' if single_cat else 'p_cat0'
            ae_x = ae_df[ae_df['item_id'].isin(x_items)].groupby(ae_group_cols)[prob_col].mean()
            ae_y = ae_df[ae_df['item_id'].isin(y_items)].groupby(ae_group_cols)[prob_col].mean()
            ae_diff = (ae_x - ae_y).values
            ae_kde = stats.gaussian_kde(ae_diff)
            ae_density = ae_kde(x_range)
            models_to_plot.append(('Autoencoder', ae_density, 'darkred', 0.6))
        
        # Plot in reverse order so first model is on top
        for label, density, color, alpha in reversed(models_to_plot):
            ax.fill_between(x_range, 0, density,
                           facecolor=color, edgecolor='black',
                           linewidth=2, label=label, alpha=alpha)
        
        # Add vertical line for behavioral result (if available)
        import json
        behavioral_file = 'single_cat_diag_data/behavioral_xvsy.json'
        try:
            with open(behavioral_file, 'r') as f:
                behavioral_data = json.load(f)
            
            # Determine which condition to use based on experiment
            if experiment == 'exp3_cond1':
                cond_key = 'condition_1'
            elif experiment == 'exp3_cond2':
                cond_key = 'condition_2'
            else:
                cond_key = 'condition_2'  # Default to classification
            
            behavioral_diff = behavioral_data[cond_key]['mean_diff']
            
            ax.axvline(behavioral_diff, color='black', linestyle='-', linewidth=2)
            ax.text(behavioral_diff, ax.get_ylim()[1] * 0.5, 'Behavioral',
                   rotation=90, va='bottom', ha='right', fontsize=11)
        except (FileNotFoundError, KeyError) as e:
            print(f"Warning: Could not load behavioral data ({e}), skipping marker")
        
        # Styling to match Exp1
        ax.set_xlim(x_min, x_max)
        ax.set_ylim(0, max(gcm_density.max(), diva_density.max()) * 1.1)
        ax.set_xlabel('Difference Score (X − Y)', fontsize=14)
        ax.set_ylabel('Density', fontsize=14)
        ax.legend(loc='upper right', fontsize=12, frameon=True, 
                 fancybox=False, edgecolor='black')
        
        # Add horizontal gridlines
        ax.yaxis.grid(True, linestyle='-', alpha=0.3, linewidth=0.5, color='gray')
        ax.set_axisbelow(True)  # Put gridlines behind data
        
        # Remove top and right spines
        ax.spines['top'].set_visible(False)
        ax.spines['right'].set_visible(False)
        ax.spines['left'].set_linewidth(1.5)
        ax.spines['bottom'].set_linewidth(1.5)
        
        # Adjust tick parameters
        ax.tick_params(axis='both', which='major', labelsize=12, width=1.5)
        
        # Tight layout
        plt.tight_layout()
        
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        
        # Save with condition-specific filename and model list
        if experiment == 'exp3_cond1':
            suffix = '_cond1'
        elif experiment == 'exp3_cond2':
            suffix = '_cond2'
        else:
            suffix = ''
        
        models_str = '_'.join(available_models)
        
        fig.savefig(output_path / f'apriori_combined_xvsy{suffix}_{models_str}.pdf', bbox_inches='tight')
        fig.savefig(output_path / f'apriori_combined_xvsy{suffix}_{models_str}.png', dpi=300, bbox_inches='tight')
        plt.close()
        
        # Return summary stats for text file
        summary = {
            'diva': {
                'mean_diff': float(diva_diff.mean()),
                'sd_diff': float(diva_diff.std()),
                'median_diff': float(np.median(diva_diff)),
                'min_diff': float(diva_diff.min()),
                'max_diff': float(diva_diff.max()),
                'n_positive': int((diva_diff > 0).sum()),
                'n_total': len(diva_diff)
            },
            'gcm': {
                'mean_diff': float(gcm_diff.mean()),
                'sd_diff': float(gcm_diff.std()),
                'median_diff': float(np.median(gcm_diff)),
                'min_diff': float(gcm_diff.min()),
                'max_diff': float(gcm_diff.max()),
                'n_positive': int((gcm_diff > 0).sum()),
                'n_total': len(gcm_diff)
            }
        }
        
        # Add autoencoder stats if available
        if autoencoder_results is not None:
            summary['autoencoder'] = {
                'mean_diff': float(ae_diff.mean()),
                'sd_diff': float(ae_diff.std()),
                'median_diff': float(np.median(ae_diff)),
                'min_diff': float(ae_diff.min()),
                'max_diff': float(ae_diff.max()),
                'n_positive': int((ae_diff > 0).sum()),
                'n_total': len(ae_diff)
            }
        
        # Add GCM single-category stats if available
        if gcm_singlecat_results is not None:
            summary['gcm_singlecat'] = {
                'mean_diff': float(gcm_sc_diff.mean()),
                'sd_diff': float(gcm_sc_diff.std()),
                'median_diff': float(np.median(gcm_sc_diff)),
                'min_diff': float(gcm_sc_diff.min()),
                'max_diff': float(gcm_sc_diff.max()),
                'n_positive': int((gcm_sc_diff > 0).sum()),
                'n_total': len(gcm_sc_diff)
            }
        
    else:  # exp2
        # For exp2: create side-by-side plots for T3 and T4
        fig, axes = plt.subplots(1, 2, figsize=(14, 5))
        
        diva_df = pd.DataFrame(diva_results['predictions'])
        gcm_df = pd.DataFrame(gcm_results['predictions'])
        
        for ax, item in zip(axes, ['T3', 'T4']):
            diva_item = diva_df[diva_df['item_id'] == item]['p_cat0'].values
            gcm_item = gcm_df[gcm_df['item_id'] == item]['p_cat0'].values
            
            # Set up x-axis range with padding
            data_min = min(gcm_item.min(), diva_item.min())
            data_max = max(gcm_item.max(), diva_item.max())
            data_range = data_max - data_min
            x_min = max(0, data_min - 0.15 * data_range)
            x_max = min(1, data_max + 0.15 * data_range)
            x_range = np.linspace(x_min, x_max, 200)
            
            # GCM density (yellow)
            gcm_kde = stats.gaussian_kde(gcm_item)
            gcm_density = gcm_kde(x_range)
            ax.fill_between(x_range, 0, gcm_density, 
                           facecolor='yellow', edgecolor='black',
                           linewidth=2, label='GCM', alpha=1.0)
            
            # DIVA density (red)
            diva_kde = stats.gaussian_kde(diva_item)
            diva_density = diva_kde(x_range)
            ax.fill_between(x_range, 0, diva_density,
                           facecolor='red', edgecolor='black',
                           linewidth=2, label='DIVA', alpha=0.7)
            
            ax.axvline(0.5, color='black', linestyle='--', linewidth=1, alpha=0.5)
            ax.set_xlim(x_min, x_max)
            ax.set_xlabel('P(Alpha)', fontsize=12)
            ax.set_ylabel('Density', fontsize=12)
            ax.set_title(f'{item}', fontsize=14)
            ax.legend(loc='upper right', fontsize=11, frameon=True,
                     fancybox=False, edgecolor='black')
            
            # Add horizontal gridlines
            ax.yaxis.grid(True, linestyle='-', alpha=0.3, linewidth=0.5, color='gray')
            ax.set_axisbelow(True)
            
            ax.spines['top'].set_visible(False)
            ax.spines['right'].set_visible(False)
            ax.spines['left'].set_linewidth(1.5)
            ax.spines['bottom'].set_linewidth(1.5)
            ax.tick_params(axis='both', which='major', labelsize=12, width=1.5)
        
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        fig.savefig(output_path / 'apriori_combined_critical.pdf', bbox_inches='tight')
        fig.savefig(output_path / 'apriori_combined_critical.png', dpi=300, bbox_inches='tight')
        plt.close()
        
        summary = {
            'diva': {
                'T3_mean': float(diva_df[diva_df['item_id'] == 'T3']['p_cat0'].mean()),
                'T4_mean': float(diva_df[diva_df['item_id'] == 'T4']['p_cat0'].mean()),
            },
            'gcm': {
                'T3_mean': float(gcm_df[gcm_df['item_id'] == 'T3']['p_cat0'].mean()),
                'T4_mean': float(gcm_df[gcm_df['item_id'] == 'T4']['p_cat0'].mean()),
            }
        }
    
    print(f"Plots saved to: {output_dir}")
    return summary


def save_apriori_summary(diva_results, gcm_results, summary_stats, experiment, output_dir):
    """Save text file with simulation methods and results.
    
    Args:
        diva_results: dict from run_apriori_diva
        gcm_results: dict from run_apriori_gcm
        summary_stats: dict from visualize_apriori_combined
        experiment: 'exp2' or 'exp3'
        output_dir: where to save
    """
    from datetime import datetime
    
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    
    with open(output_path / 'apriori_summary.txt', 'w') as f:
        f.write("=" * 80 + "\n")
        f.write("A PRIORI MODEL SIMULATIONS SUMMARY\n")
        f.write("=" * 80 + "\n\n")
        
        f.write(f"Experiment: {experiment.upper()}\n")
        f.write(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        
        f.write("-" * 80 + "\n")
        f.write("METHODS\n")
        f.write("-" * 80 + "\n\n")
        
        # DIVA methods
        f.write("DIVA:\n")
        f.write(f"  Parameter sampling: Random sampling from parameter space\n")
        f.write(f"  Number of parameter sets: {diva_results['n_samples']}\n")
        f.write(f"  Replications per set: {diva_results['n_reps']}\n")
        f.write(f"  Random seed: {diva_results['seed']}\n")
        f.write(f"  Parameter space:\n")
        for param, values in DIVA_PARAM_SPACE.items():
            f.write(f"    {param}: {values}\n")
        f.write(f"  Training: 32 epochs, random order per epoch\n")
        f.write(f"  Total simulations: {diva_results['n_samples']} sets × {diva_results['n_reps']} reps = "
                f"{diva_results['n_samples'] * diva_results['n_reps']}\n\n")
        
        # GCM methods
        f.write("GCM:\n")
        f.write(f"  Parameter sampling: Full grid search\n")
        f.write(f"  Number of parameter sets: {gcm_results['n_samples']}\n")
        f.write(f"  Random seed: {gcm_results['seed']} (deterministic model)\n")
        f.write(f"  Parameter space:\n")
        for param, values in GCM_PARAM_SPACE.items():
            if param == 'w1':
                f.write(f"    {param}: 9 values from 0.1 to 0.9\n")
            else:
                f.write(f"    {param}: {values}\n")
        f.write(f"  Distance metric: City-block (r=1)\n\n")
        
        f.write("-" * 80 + "\n")
        f.write("RESULTS\n")
        f.write("-" * 80 + "\n\n")
        
        if experiment.startswith('exp3'):  # exp3, exp3_cond1, exp3_cond2
            f.write("Critical comparison: P(Alpha|X items) - P(Alpha|Y items)\n\n")
            
            f.write("DIVA predictions:\n")
            f.write(f"  Mean difference: {summary_stats['diva']['mean_diff']:.4f}\n")
            f.write(f"  SD: {summary_stats['diva']['sd_diff']:.4f}\n")
            f.write(f"  Median: {summary_stats['diva']['median_diff']:.4f}\n")
            f.write(f"  Range: [{summary_stats['diva']['min_diff']:.4f}, "
                   f"{summary_stats['diva']['max_diff']:.4f}]\n")
            f.write(f"  Proportion showing X > Y: "
                   f"{summary_stats['diva']['n_positive']}/{summary_stats['diva']['n_total']} "
                   f"({100*summary_stats['diva']['n_positive']/summary_stats['diva']['n_total']:.1f}%)\n\n")
            
            f.write("GCM predictions:\n")
            f.write(f"  Mean difference: {summary_stats['gcm']['mean_diff']:.4f}\n")
            f.write(f"  SD: {summary_stats['gcm']['sd_diff']:.4f}\n")
            f.write(f"  Median: {summary_stats['gcm']['median_diff']:.4f}\n")
            f.write(f"  Range: [{summary_stats['gcm']['min_diff']:.4f}, "
                   f"{summary_stats['gcm']['max_diff']:.4f}]\n")
            f.write(f"  Proportion showing X > Y: "
                   f"{summary_stats['gcm']['n_positive']}/{summary_stats['gcm']['n_total']} "
                   f"({100*summary_stats['gcm']['n_positive']/summary_stats['gcm']['n_total']:.1f}%)\n\n")
            
            f.write("Interpretation:\n")
            f.write("  DIVA predicts coherence-based generalization (X > Y) when the model\n")
            f.write("  successfully extracts the diagonal correlation in the Alpha category.\n")
            f.write("  GCM predicts similarity-based generalization (X ≈ Y) because both item\n")
            f.write("  sets are equidistant from training exemplars under city-block distance.\n\n")
        
        else:  # exp2
            f.write("Critical items: T3 and T4 (on Alpha diagonal, near Beta exemplars)\n\n")
            
            f.write("DIVA predictions:\n")
            f.write(f"  T3 mean P(Alpha): {summary_stats['diva']['T3_mean']:.4f}\n")
            f.write(f"  T4 mean P(Alpha): {summary_stats['diva']['T4_mean']:.4f}\n\n")
            
            f.write("GCM predictions:\n")
            f.write(f"  T3 mean P(Alpha): {summary_stats['gcm']['T3_mean']:.4f}\n")
            f.write(f"  T4 mean P(Alpha): {summary_stats['gcm']['T4_mean']:.4f}\n\n")
            
            f.write("Interpretation:\n")
            f.write("  DIVA may predict Alpha responses if it extracts the diagonal correlation.\n")
            f.write("  GCM predicts Beta responses based on proximity to Beta exemplars.\n\n")
        
        f.write("=" * 80 + "\n")
    
    print(f"Summary saved to: {output_path / 'apriori_summary.txt'}")


# ============================================================================
# MAIN
# ============================================================================

def main():
    parser = argparse.ArgumentParser(description='Run a priori model simulations')
    parser.add_argument('--experiment', type=str, required=True,
                       choices=['exp2', 'exp3', 'exp3_cond1', 'exp3_cond2'],
                       help='Which experiment to simulate')
    parser.add_argument('--model', type=str, required=False,
                       choices=['diva', 'gcm', 'autoencoder', 'gcm_singlecat', 'both', 'all'],
                       default='both',
                       help='Which model to simulate (default: both)')
    parser.add_argument('--n_samples', type=int, default=500,
                       help='Number of parameter sets (DIVA only)')
    parser.add_argument('--n_reps', type=int, default=10,
                       help='Replications per parameter set (DIVA only)')
    parser.add_argument('--seed', type=int, default=42,
                       help='Random seed')
    parser.add_argument('--output_dir', type=str, default=None,
                       help='Output directory (default: {experiment}_data/modeling/apriori)')
    
    args = parser.parse_args()
    
    # Handle 'both' and 'all' options
    if args.model == 'both':
        models_to_run = ['diva', 'gcm']
    elif args.model == 'all':
        models_to_run = ['diva', 'autoencoder', 'gcm', 'gcm_singlecat']
    else:
        models_to_run = [args.model]
    
    # Set output directory with apriori subdirectory
    if args.output_dir is None:
        if args.experiment.startswith('exp3'):
            exp_dir = 'single_cat_diag_data'
        else:
            exp_dir = 'globloc_data'
        args.output_dir = f'{exp_dir}/modeling/apriori'
    
    # Run simulations
    print(f"\nRunning a priori simulations for {args.experiment}...")
    print(f"Models to run: {', '.join(models_to_run)}\n")
    
    results = {}
    single_cat = is_single_category(args.experiment)
    
    # Run DIVA
    if 'diva' in models_to_run:
        print(f"\n{'='*80}")
        print(f"Running DIVA simulation...")
        print(f"{'='*80}")
        results['diva'] = run_apriori_diva(args.experiment, args.n_samples, 
                                          args.n_reps, args.seed)
        save_results(results['diva'], args.experiment, args.output_dir,
                    'apriori_diva')
    
    # Run Autoencoder (only for single-category experiments)
    if 'autoencoder' in models_to_run:
        print(f"\n{'='*80}")
        print(f"Running Autoencoder simulation (single-channel DIVA)...")
        print(f"{'='*80}")
        if single_cat:
            # Note: run_apriori_diva automatically uses single-channel for exp3_cond1
            results['autoencoder'] = run_apriori_diva(args.experiment, args.n_samples,
                                                      args.n_reps, args.seed)
            save_results(results['autoencoder'], args.experiment, args.output_dir,
                        'apriori_autoencoder')
        else:
            print("Autoencoder only available for single-category experiments (exp3_cond1)")
    
    # Run GCM
    if 'gcm' in models_to_run:
        print(f"\n{'='*80}")
        print(f"Running GCM simulation...")
        print(f"{'='*80}")
        results['gcm'] = run_apriori_gcm(args.experiment, args.seed)
        save_results(results['gcm'], args.experiment, args.output_dir,
                    'apriori_gcm')
    
    # Run GCM single-category (only for single-category experiments)
    if 'gcm_singlecat' in models_to_run:
        print(f"\n{'='*80}")
        print(f"Running GCM simulation (single-category)...")
        print(f"{'='*80}")
        if single_cat:
            # Note: run_apriori_gcm automatically uses single-channel for exp3_cond1
            results['gcm_singlecat'] = run_apriori_gcm(args.experiment, args.seed)
            save_results(results['gcm_singlecat'], args.experiment, args.output_dir,
                        'apriori_gcm_singlecat')
        else:
            print("Single-category GCM only available for single-category experiments (exp3_cond1)")
    
    # Create combined visualization if we have at least DIVA and GCM results
    if 'diva' in results and 'gcm' in results:
        print(f"\n{'='*80}")
        print(f"Creating combined visualization...")
        print(f"{'='*80}")
        
        # Pass all available model results
        autoencoder_res = results.get('autoencoder', None)
        gcm_singlecat_res = results.get('gcm_singlecat', None)
        
        summary_stats = visualize_apriori_combined(
            results['diva'], results['gcm'],
            args.experiment, args.output_dir,
            autoencoder_results=autoencoder_res,
            gcm_singlecat_results=gcm_singlecat_res
        )
        save_apriori_summary(results['diva'], results['gcm'], summary_stats,
                           args.experiment, args.output_dir)
    elif len(results) == 1:
        print(f"\nOnly one model run - skipping comparison visualization")
    else:
        print(f"\nNo models were run!")
    
    print("\n" + "="*80)
    print("A priori simulation complete!")
    print("="*80)


if __name__ == '__main__':
    main()
