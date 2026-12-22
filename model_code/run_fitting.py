"""Post-hoc model fitting: find best parameters and compare models.

Optimizes DIVA and GCM parameters to fit human data, then compares
model performance quantitatively and qualitatively.

Usage:
    python run_fitting.py --experiment exp3_cond1 --models diva gcm
    python run_fitting.py --experiment exp3_cond2 --method cmaes
    python run_fitting.py --experiment exp2
"""

import numpy as np
import argparse
from pathlib import Path
import matplotlib.pyplot as plt
import pandas as pd
from tqdm import tqdm
from scipy.optimize import minimize
from datetime import datetime

from modeling_utils import (
    load_experiment_config,
    prepare_stimuli_for_models,
    load_human_data,
    calculate_mse,
    save_results,
    format_parameter_string
)
import diva
import gcm
import diva_singlecat
import gcm_singlecat


# ============================================================================
# PARAMETER BOUNDS FOR OPTIMIZATION
# ============================================================================

DIVA_BOUNDS = {
    'n_hid': (2, 8),      # discrete: will round
    'lr': (0.05, 0.3),
    'wr': (0.5, 2.0),
    'beta': (0, 5)
}

DIVA_SINGLECAT_BOUNDS = {
    'n_hid': (2, 8),
    'lr': (0.05, 0.3),
    'wr': (0.5, 2.0),
    'beta': (0, 5),
    'threshold': (0.01, 1.0)  # SSE threshold
}

GCM_BOUNDS = {
    'c': (0.5, 10),
    'r': (1, 2),          # City-block (1) or Euclidean (2)
    'phi': (0.5, 10),
    'w1': (0.1, 0.9)      # w2 = 1 - w1
}

GCM_SINGLECAT_BOUNDS = {
    'c': (0.5, 10),
    'r': (1, 2),          # City-block (1) or Euclidean (2)
    'phi': (0.5, 10),
    'w1': (0.1, 0.9),
    'threshold': (0.5, 20.0)  # Activation threshold
}


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def is_single_category(experiment):
    """Check if experiment uses single-category learning."""
    return experiment == 'exp3_cond1'


# ============================================================================
# OBJECTIVE FUNCTIONS (for optimization)
# ============================================================================

def objective_diva(params_array, experiment, human_data, stim_data, n_reps=50, seed=42, fit_on='all', use_response_scaling=True):
    """Objective function for DIVA optimization.
    
    Args:
        params_array: [n_hid, lr, wr, beta] or [n_hid, lr, wr, beta, threshold]
        experiment: experiment name
        human_data: dict from load_human_data()
        stim_data: dict from prepare_stimuli_for_models()
        n_reps: number of training replications (DIVA is stochastic)
        seed: random seed base
        fit_on: 'all' or 'train_only' - which items to compute MSE on
        use_response_scaling: if False, disable beta (focusing)
    
    Returns:
        MSE between model and human probabilities (lower is better)
    """
    single_cat = is_single_category(experiment)
    
    # Unpack and validate parameters
    n_hid = int(round(params_array[0]))  # discrete
    n_hid = max(2, min(8, n_hid))  # enforce bounds
    
    if single_cat:
        lr, wr, beta, threshold = params_array[1:]
        cfg = {**diva_singlecat.DEFAULTS, 'n_hid': n_hid, 'lr': lr, 
               'wr': wr, 'beta': beta, 'threshold': threshold}
    else:
        lr, wr, beta = params_array[1:]
        cfg = {**diva.DEFAULTS, 'n_hid': n_hid, 'lr': lr, 'wr': wr, 'beta': beta}
    
    # Run multiple replications and average predictions
    all_probs = []
    for rep in range(n_reps):
        rng = np.random.default_rng(seed + rep)
        n_feat = stim_data['train_stimuli'].shape[1]
        
        if single_cat:
            # Train single-category DIVA
            iw, ow = diva_singlecat.get_wts(n_feat, cfg['n_hid'], rng,
                                            cfg['wr'], 0.0, cfg.get('init', 'uniform'))
            params = {'iw': iw, 'ow': ow}
            
            x_train = diva_singlecat.encode(stim_data['train_stimuli'], 
                                           cfg.get('coding', 'pm1'))
            for epoch in range(32):
                order = rng.permutation(len(stim_data['train_stimuli']))
                for idx in order:
                    diva_singlecat.trial(params, x_train[idx], cfg)
            
            x_test = diva_singlecat.encode(stim_data['test_stimuli'], 
                                          cfg.get('coding', 'pm1'))
            probs = np.array([diva_singlecat.response(params, x, cfg, use_response_scaling) for x in x_test])
        else:
            # Train two-category DIVA
            iw, ow = diva.get_wts(n_feat, cfg['n_hid'], 2, rng,
                                 cfg['wr'], 0.0, cfg.get('init', 'uniform'))
            params = {'iw': iw, 'ow': ow}
            
            x_train = diva.encode(stim_data['train_stimuli'], cfg.get('coding', 'pm1'))
            for epoch in range(32):
                order = rng.permutation(len(stim_data['train_stimuli']))
                for idx in order:
                    diva.trial(params, x_train[idx], stim_data['train_labels'][idx], cfg)
            
            x_test = diva.encode(stim_data['test_stimuli'], cfg.get('coding', 'pm1'))
            probs = np.array([diva.response(params, x, cfg) for x in x_test])
        
        all_probs.append(probs)
    
    # Average across replications
    avg_probs = np.mean(all_probs, axis=0)
    
    # Build model predictions dict
    model_probs = {item_id: avg_probs[i] for i, item_id in enumerate(stim_data['test_ids'])}
    
    # Filter to training items only if requested
    if fit_on == 'train_only':
        train_item_ids = [id for id in stim_data['test_ids'] 
                         if id.startswith('A') or id.startswith('NotA') or 
                            id.startswith('Alpha') or id.startswith('Beta')]
        mse_result = calculate_mse(model_probs, human_data, items=train_item_ids)
    else:
        mse_result = calculate_mse(model_probs, human_data)
    
    return mse_result['mse']


def objective_gcm(params_array, experiment, human_data, stim_data, fit_on='all', use_response_scaling=True):
    """Objective function for GCM optimization.
    
    Args:
        params_array: [c, r, phi, w1] or [c, r, phi, w1, threshold]
        experiment: experiment name
        human_data: dict from load_human_data()
        stim_data: dict from prepare_stimuli_for_models()
        fit_on: 'all' or 'train_only' - which items to compute MSE on
        use_response_scaling: if False, disable phi (response scaling)
    
    Returns:
        MSE between model and human probabilities (lower is better)
    """
    single_cat = is_single_category(experiment)
    
    if single_cat:
        c, r, phi, w1, threshold = params_array
        w2 = 1 - w1
        
        gcm_params = gcm_singlecat.build_params(stim_data['train_stimuli'].shape[1],
                                                w1, w2)
        probs = gcm_singlecat.response(gcm_params, stim_data['test_stimuli'],
                                       stim_data['train_stimuli'], c, r, phi, threshold,
                                       use_response_scaling)
    else:
        c, r, phi, w1 = params_array
        w2 = 1 - w1
        
        n_cat = 2
        exemplar_labels = np.eye(n_cat)[stim_data['train_labels']]
        gcm_params = gcm.build_params(stim_data['train_stimuli'].shape[1], exemplar_labels)
        gcm_params['attention_weights'] = np.array([[w1, w2]])
        
        probs = gcm.response(gcm_params, stim_data['test_stimuli'],
                            stim_data['train_stimuli'], c, r, phi)
    
    # Build model predictions dict
    model_probs = {item_id: probs[i] for i, item_id in enumerate(stim_data['test_ids'])}
    
    # Filter to training items only if requested
    if fit_on == 'train_only':
        train_item_ids = [id for id in stim_data['test_ids'] 
                         if id.startswith('A') or id.startswith('NotA') or 
                            id.startswith('Alpha') or id.startswith('Beta')]
        mse_result = calculate_mse(model_probs, human_data, items=train_item_ids)
    else:
        mse_result = calculate_mse(model_probs, human_data)
    
    return mse_result['mse']


# ============================================================================
# FITTING FUNCTIONS
# ============================================================================

def fit_diva(experiment, method='cmaes', n_reps=50, seed=42, fit_on='all', use_response_scaling=False):
    """Optimize DIVA parameters to fit human data.
    
    Args:
        experiment: 'exp2', 'exp3_cond1', or 'exp3_cond2'
        method: 'grid', 'cmaes', or 'nelder-mead'
        n_reps: replications per parameter evaluation
        seed: random seed
        fit_on: 'all' or 'train_only' - which items to fit to
        use_response_scaling: if True, include beta (feature focusing) as free parameter
    
    Returns:
        dict with best_params, mse, predictions, method info
    """
    print(f"\nFitting DIVA to {experiment} using {method}...")
    print(f"Response scaling (beta): {'ENABLED' if use_response_scaling else 'DISABLED'}")
    
    # Load data with use_response_scaling override
    config = load_experiment_config(experiment, use_response_scaling=use_response_scaling)
    stim_data = prepare_stimuli_for_models(experiment)
    single_cat = is_single_category(experiment)
    use_response_scaling_flag = config.get('use_response_scaling', True)
    
    # Apply learning criterion (5/7 = 71.4%)
    learning_criterion = {'min_correct': 5, 'total_items': 7}
    human_data = load_human_data(experiment, phase='test', 
                                 learning_criterion=learning_criterion)
    
    # Select bounds based on single vs two category
    bounds_dict = DIVA_SINGLECAT_BOUNDS if single_cat else DIVA_BOUNDS
    
    if method == 'grid':
        # Coarse grid search
        print("Running grid search (this may take a while)...")
        grid_n_hid = [2, 3, 4, 5, 6, 8]
        grid_lr = [0.05, 0.1, 0.15, 0.2, 0.25, 0.3]
        grid_wr = [0.5, 1.0, 1.5, 2.0]
        grid_beta = [0, 1, 2, 3, 5]
        
        if single_cat:
            grid_threshold = [0.01, 0.05, 0.1, 0.2, 0.5, 1.0]
            total = len(grid_n_hid) * len(grid_lr) * len(grid_wr) * len(grid_beta) * len(grid_threshold)
        else:
            total = len(grid_n_hid) * len(grid_lr) * len(grid_wr) * len(grid_beta)
        
        best_mse = np.inf
        best_params = None
        pbar = tqdm(total=total, desc="Grid search")
        
        for n_hid in grid_n_hid:
            for lr in grid_lr:
                for wr in grid_wr:
                    for beta in grid_beta:
                        if single_cat:
                            for threshold in grid_threshold:
                                params_array = [n_hid, lr, wr, beta, threshold]
                                mse = objective_diva(params_array, experiment, human_data,
                                                   stim_data, n_reps, seed, fit_on, use_response_scaling)
                                if mse < best_mse:
                                    best_mse = mse
                                    best_params = {'n_hid': n_hid, 'lr': lr, 'wr': wr, 
                                                 'beta': beta, 'threshold': threshold}
                                pbar.update(1)
                        else:
                            params_array = [n_hid, lr, wr, beta]
                            mse = objective_diva(params_array, experiment, human_data,
                                               stim_data, n_reps, seed, fit_on, use_response_scaling)
                            if mse < best_mse:
                                best_mse = mse
                                best_params = {'n_hid': n_hid, 'lr': lr, 'wr': wr, 'beta': beta}
                            pbar.update(1)
        
        pbar.close()
        
    elif method == 'cmaes':
        # CMA-ES optimization
        try:
            import cma
        except ImportError:
            raise ImportError("CMA-ES requires: pip install cma")
        
        print("Running CMA-ES optimization...")
        
        # Initial guess and bounds
        if single_cat:
            x0 = [5, 0.175, 1.25, 2.5, 0.1]  # [n_hid, lr, wr, beta, threshold]
            bounds = [[bounds_dict['n_hid'][0], bounds_dict['lr'][0],
                      bounds_dict['wr'][0], bounds_dict['beta'][0], bounds_dict['threshold'][0]],
                     [bounds_dict['n_hid'][1], bounds_dict['lr'][1],
                      bounds_dict['wr'][1], bounds_dict['beta'][1], bounds_dict['threshold'][1]]]
        else:
            x0 = [5, 0.175, 1.25, 2.5]  # [n_hid, lr, wr, beta]
            bounds = [[bounds_dict['n_hid'][0], bounds_dict['lr'][0],
                      bounds_dict['wr'][0], bounds_dict['beta'][0]],
                     [bounds_dict['n_hid'][1], bounds_dict['lr'][1],
                      bounds_dict['wr'][1], bounds_dict['beta'][1]]]
        
        # Run CMA-ES with progress bar
        es = cma.CMAEvolutionStrategy(x0, 0.5, {'bounds': bounds, 'seed': seed,
                                                 'verbose': -1})
        
        # Create progress bar (CMA-ES typically runs 100-300 iterations)
        pbar = tqdm(desc="CMA-ES iterations", unit="iter")
        
        while not es.stop():
            solutions = es.ask()
            fitness = [objective_diva(x, experiment, human_data, stim_data,
                                     n_reps, seed, fit_on, use_response_scaling) for x in solutions]
            es.tell(solutions, fitness)
            
            # Update progress bar with current best fitness
            pbar.update(1)
            pbar.set_postfix({'best_MSE': f'{es.result.fbest:.6f}'})
        
        pbar.close()
        
        best_params_array = es.result.xbest
        best_mse = es.result.fbest
        
        if single_cat:
            best_params = {
                'n_hid': int(round(best_params_array[0])),
                'lr': float(best_params_array[1]),
                'wr': float(best_params_array[2]),
                'beta': float(best_params_array[3]),
                'threshold': float(best_params_array[4])
            }
        else:
            best_params = {
                'n_hid': int(round(best_params_array[0])),
                'lr': float(best_params_array[1]),
                'wr': float(best_params_array[2]),
                'beta': float(best_params_array[3])
            }
        
    else:  # nelder-mead
        print("Running Nelder-Mead optimization...")
        
        if single_cat:
            x0 = [5, 0.175, 1.25, 2.5, 0.1]
            bounds = [(bounds_dict['n_hid'][0], bounds_dict['n_hid'][1]),
                     (bounds_dict['lr'][0], bounds_dict['lr'][1]),
                     (bounds_dict['wr'][0], bounds_dict['wr'][1]),
                     (bounds_dict['beta'][0], bounds_dict['beta'][1]),
                     (bounds_dict['threshold'][0], bounds_dict['threshold'][1])]
        else:
            x0 = [5, 0.175, 1.25, 2.5]
            bounds = [(bounds_dict['n_hid'][0], bounds_dict['n_hid'][1]),
                     (bounds_dict['lr'][0], bounds_dict['lr'][1]),
                     (bounds_dict['wr'][0], bounds_dict['wr'][1]),
                     (bounds_dict['beta'][0], bounds_dict['beta'][1])]
        
        # Progress tracking for Nelder-Mead
        pbar = tqdm(total=200, desc="Nelder-Mead iterations", unit="iter")
        iteration_count = [0]
        
        def callback(xk):
            iteration_count[0] += 1
            pbar.update(1)
        
        result = minimize(objective_diva, x0,
                         args=(experiment, human_data, stim_data, n_reps, seed, fit_on, use_response_scaling),
                         method='Nelder-Mead', bounds=bounds,
                         callback=callback,
                         options={'maxiter': 200, 'disp': False})
        
        pbar.close()
        
        if single_cat:
            best_params = {
                'n_hid': int(round(result.x[0])),
                'lr': float(result.x[1]),
                'wr': float(result.x[2]),
                'beta': float(result.x[3]),
                'threshold': float(result.x[4])
            }
        else:
            best_params = {
                'n_hid': int(round(result.x[0])),
                'lr': float(result.x[1]),
                'wr': float(result.x[2]),
                'beta': float(result.x[3])
            }
        best_mse = result.fun
    
    # Get final predictions with best parameters
    print(f"\nBest parameters: {format_parameter_string(best_params)}")
    print(f"MSE: {best_mse:.6f}")
    
    # Generate predictions with more replications for stability
    final_probs = []
    if single_cat:
        cfg = {**diva_singlecat.DEFAULTS, **best_params}
    else:
        cfg = {**diva.DEFAULTS, **best_params}
    
    for rep in tqdm(range(100), desc="Generating final predictions"):  # More reps for final predictions
        rng = np.random.default_rng(seed + 1000 + rep)
        n_feat = stim_data['train_stimuli'].shape[1]
        
        if single_cat:
            iw, ow = diva_singlecat.get_wts(n_feat, cfg['n_hid'], rng,
                                            cfg['wr'], 0.0, cfg.get('init', 'uniform'))
            params = {'iw': iw, 'ow': ow}
            
            x_train = diva_singlecat.encode(stim_data['train_stimuli'], 
                                           cfg.get('coding', 'pm1'))
            for epoch in range(32):
                order = rng.permutation(len(stim_data['train_stimuli']))
                for idx in order:
                    diva_singlecat.trial(params, x_train[idx], cfg)
            
            x_test = diva_singlecat.encode(stim_data['test_stimuli'], 
                                          cfg.get('coding', 'pm1'))
            probs = np.array([diva_singlecat.response(params, x, cfg, use_response_scaling) for x in x_test])
        else:
            iw, ow = diva.get_wts(n_feat, cfg['n_hid'], 2, rng,
                                 cfg['wr'], 0.0, cfg.get('init', 'uniform'))
            params = {'iw': iw, 'ow': ow}
            
            x_train = diva.encode(stim_data['train_stimuli'], cfg.get('coding', 'pm1'))
            for epoch in range(32):
                order = rng.permutation(len(stim_data['train_stimuli']))
                for idx in order:
                    diva.trial(params, x_train[idx], stim_data['train_labels'][idx], cfg)
            
            x_test = diva.encode(stim_data['test_stimuli'], cfg.get('coding', 'pm1'))
            probs = np.array([diva.response(params, x, cfg) for x in x_test])
        
        final_probs.append(probs)
    
    avg_probs = np.mean(final_probs, axis=0)
    predictions = {item_id: avg_probs[i].tolist() 
                  for i, item_id in enumerate(stim_data['test_ids'])}
    
    # Compute MSE on training items (what we fit to)
    train_item_ids = [id for id in stim_data['test_ids'] 
                     if id.startswith('A') or id.startswith('NotA') or 
                        id.startswith('Alpha') or id.startswith('Beta')]
    train_mse = calculate_mse(predictions, human_data, items=train_item_ids)['mse']
    
    # Compute MSE on all items (full evaluation)
    all_mse = calculate_mse(predictions, human_data)['mse']
    
    return {
        'model': 'diva',
        'experiment': experiment,
        'method': method,
        'best_params': best_params,
        'mse': float(best_mse),  # MSE on items we fit to
        'mse_train': float(train_mse),  # MSE on training items
        'mse_all': float(all_mse),  # MSE on all items
        'predictions': predictions,
        'n_reps': n_reps,
        'seed': seed,
        'fit_on': fit_on
    }


def fit_gcm(experiment, method='nelder-mead', seed=42, fit_on='all', use_response_scaling=False):
    """Optimize GCM parameters to fit human data.
    
    Args:
        experiment: 'exp2', 'exp3_cond1', or 'exp3_cond2'
        method: 'nelder-mead', 'cmaes', or 'grid'
        seed: random seed
        fit_on: 'all' or 'train_only' - which items to fit to
        use_response_scaling: if True, include phi (response scaling) as free parameter
    
    Returns:
        dict with best_params, mse, predictions, method info
    """
    print(f"\nFitting GCM to {experiment} using {method}...")
    print(f"Response scaling (phi): {'ENABLED' if use_response_scaling else 'DISABLED'}")
    
    # Load data with use_response_scaling override
    config = load_experiment_config(experiment, use_response_scaling=use_response_scaling)
    stim_data = prepare_stimuli_for_models(experiment)
    single_cat = is_single_category(experiment)
    use_response_scaling_flag = config.get('use_response_scaling', True)
    
    # Apply learning criterion (5/7 = 71.4%)
    learning_criterion = {'min_correct': 5, 'total_items': 7}
    human_data = load_human_data(experiment, phase='test',
                                 learning_criterion=learning_criterion)
    
    # Select bounds based on single vs two category
    bounds_dict = GCM_SINGLECAT_BOUNDS if single_cat else GCM_BOUNDS
    
    if method == 'grid':
        # Grid search
        print("Running grid search...")
        grid_c = [0.5, 1, 2, 4, 6, 8, 10]
        grid_r = [1, 2]  # City-block and Euclidean
        grid_phi = [0.5, 1, 2, 4, 6, 8, 10]
        grid_w1 = np.linspace(0.1, 0.9, 9)
        
        if single_cat:
            grid_threshold = [0.5, 1.0, 2.0, 5.0, 10.0, 20.0]
            total = len(grid_c) * len(grid_r) * len(grid_phi) * len(grid_w1) * len(grid_threshold)
        else:
            total = len(grid_c) * len(grid_r) * len(grid_phi) * len(grid_w1)
        
        best_mse = np.inf
        best_params = None
        pbar = tqdm(total=total, desc="Grid search")
        
        for c in grid_c:
            for r in grid_r:
                for phi in grid_phi:
                    for w1 in grid_w1:
                        if single_cat:
                            for threshold in grid_threshold:
                                params_array = [c, r, phi, w1, threshold]
                                mse = objective_gcm(params_array, experiment, human_data, 
                                                  stim_data, fit_on, use_response_scaling)
                                if mse < best_mse:
                                    best_mse = mse
                                    best_params = {'c': c, 'r': r, 'phi': phi, 'w1': w1, 
                                                 'w2': 1-w1, 'threshold': threshold}
                                pbar.update(1)
                        else:
                            params_array = [c, r, phi, w1]
                            mse = objective_gcm(params_array, experiment, human_data, 
                                              stim_data, fit_on, use_response_scaling)
                            if mse < best_mse:
                                best_mse = mse
                                best_params = {'c': c, 'r': r, 'phi': phi, 'w1': w1, 'w2': 1-w1}
                            pbar.update(1)
        
        pbar.close()
        
    elif method == 'cmaes':
        # CMA-ES optimization
        try:
            import cma
        except ImportError:
            raise ImportError("CMA-ES requires: pip install cma")
        
        print("Running CMA-ES optimization...")
        
        if single_cat:
            x0 = [5.25, 1.5, 5.25, 0.5, 5.0]  # [c, r, phi, w1, threshold]
            bounds = [[bounds_dict['c'][0], bounds_dict['r'][0], bounds_dict['phi'][0], 
                      bounds_dict['w1'][0], bounds_dict['threshold'][0]],
                     [bounds_dict['c'][1], bounds_dict['r'][1], bounds_dict['phi'][1], 
                      bounds_dict['w1'][1], bounds_dict['threshold'][1]]]
        else:
            x0 = [5.25, 1.5, 5.25, 0.5]  # [c, r, phi, w1]
            bounds = [[bounds_dict['c'][0], bounds_dict['r'][0], bounds_dict['phi'][0], 
                      bounds_dict['w1'][0]],
                     [bounds_dict['c'][1], bounds_dict['r'][1], bounds_dict['phi'][1], 
                      bounds_dict['w1'][1]]]
        
        es = cma.CMAEvolutionStrategy(x0, 1.0, {'bounds': bounds, 'seed': seed,
                                                 'verbose': -1})
        
        # Create progress bar
        pbar = tqdm(desc="CMA-ES iterations", unit="iter")
        
        while not es.stop():
            solutions = es.ask()
            fitness = [objective_gcm(x, experiment, human_data, stim_data, fit_on, use_response_scaling)
                      for x in solutions]
            es.tell(solutions, fitness)
            
            # Update progress bar
            pbar.update(1)
            pbar.set_postfix({'best_MSE': f'{es.result.fbest:.6f}'})
        
        pbar.close()
        
        best_params_array = es.result.xbest
        best_mse = es.result.fbest
        
        if single_cat:
            best_params = {
                'c': float(best_params_array[0]),
                'r': float(best_params_array[1]),
                'phi': float(best_params_array[2]),
                'w1': float(best_params_array[3]),
                'w2': float(1 - best_params_array[3]),
                'threshold': float(best_params_array[4])
            }
        else:
            best_params = {
                'c': float(best_params_array[0]),
                'r': float(best_params_array[1]),
                'phi': float(best_params_array[2]),
                'w1': float(best_params_array[3]),
                'w2': float(1 - best_params_array[3])
            }
        
    else:  # nelder-mead (default for GCM)
        print("Running Nelder-Mead optimization...")
        
        if single_cat:
            x0 = [5.25, 1.5, 5.25, 0.5, 5.0]
            bounds = [(bounds_dict['c'][0], bounds_dict['c'][1]),
                     (bounds_dict['r'][0], bounds_dict['r'][1]),
                     (bounds_dict['phi'][0], bounds_dict['phi'][1]),
                     (bounds_dict['w1'][0], bounds_dict['w1'][1]),
                     (bounds_dict['threshold'][0], bounds_dict['threshold'][1])]
        else:
            x0 = [5.25, 1.5, 5.25, 0.5]
            bounds = [(bounds_dict['c'][0], bounds_dict['c'][1]),
                     (bounds_dict['r'][0], bounds_dict['r'][1]),
                     (bounds_dict['phi'][0], bounds_dict['phi'][1]),
                     (bounds_dict['w1'][0], bounds_dict['w1'][1])]
        
        # Progress tracking
        pbar = tqdm(total=500, desc="Nelder-Mead iterations", unit="iter")
        iteration_count = [0]
        
        def callback(xk):
            iteration_count[0] += 1
            pbar.update(1)
        
        result = minimize(objective_gcm, x0,
                         args=(experiment, human_data, stim_data, fit_on, use_response_scaling),
                         method='Nelder-Mead', bounds=bounds,
                         callback=callback,
                         options={'maxiter': 500, 'disp': False})
        
        pbar.close()
        
        if single_cat:
            best_params = {
                'c': float(result.x[0]),
                'r': float(result.x[1]),
                'phi': float(result.x[2]),
                'w1': float(result.x[3]),
                'w2': float(1 - result.x[3]),
                'threshold': float(result.x[4])
            }
        else:
            best_params = {
                'c': float(result.x[0]),
                'r': float(result.x[1]),
                'phi': float(result.x[2]),
                'w1': float(result.x[3]),
                'w2': float(1 - result.x[3])
            }
        best_mse = result.fun
    
    print(f"\nBest parameters: {format_parameter_string(best_params)}")
    print(f"MSE: {best_mse:.6f}")
    
    # Get final predictions
    if single_cat:
        gcm_params = gcm_singlecat.build_params(stim_data['train_stimuli'].shape[1],
                                                best_params['w1'], best_params['w2'])
        probs = gcm_singlecat.response(gcm_params, stim_data['test_stimuli'],
                                       stim_data['train_stimuli'],
                                       best_params['c'], best_params['r'], best_params['phi'],
                                       best_params['threshold'], use_response_scaling)
    else:
        n_cat = 2
        exemplar_labels = np.eye(n_cat)[stim_data['train_labels']]
        gcm_params = gcm.build_params(stim_data['train_stimuli'].shape[1], exemplar_labels)
        gcm_params['attention_weights'] = np.array([[best_params['w1'], best_params['w2']]])
        
        probs = gcm.response(gcm_params, stim_data['test_stimuli'],
                            stim_data['train_stimuli'],
                            best_params['c'], best_params['r'], best_params['phi'])
    
    predictions = {item_id: probs[i].tolist() 
                  for i, item_id in enumerate(stim_data['test_ids'])}
    
    # Compute MSE on training items (what we fit to)
    train_item_ids = [id for id in stim_data['test_ids'] 
                     if id.startswith('A') or id.startswith('NotA') or 
                        id.startswith('Alpha') or id.startswith('Beta')]
    train_mse = calculate_mse(predictions, human_data, items=train_item_ids)['mse']
    
    # Compute MSE on all items (full evaluation)
    all_mse = calculate_mse(predictions, human_data)['mse']
    
    return {
        'model': 'gcm',
        'experiment': experiment,
        'method': method,
        'best_params': best_params,
        'mse': float(best_mse),  # MSE on items we fit to
        'mse_train': float(train_mse),  # MSE on training items
        'mse_all': float(all_mse),  # MSE on all items
        'predictions': predictions,
        'seed': seed,
        'fit_on': fit_on
    }


# ============================================================================
# MODEL COMPARISON AND VISUALIZATION
# ============================================================================

def compare_models(diva_results, gcm_results, experiment, output_dir):
    """Compare DIVA and GCM fits with visualizations.
    
    Args:
        diva_results: dict from fit_diva()
        gcm_results: dict from fit_gcm()
        experiment: experiment name
        output_dir: where to save outputs
    
    Returns:
        dict with comparison statistics
    """
    print(f"\nComparing models for {experiment}...")
    
    # Extract fit_on mode from results (should be same for both models)
    fit_on = diva_results.get('fit_on', 'all')
    
    # Create condition suffix for filenames
    cond_suffix = experiment.split('_')[-1] if 'cond' in experiment else ''
    base_suffix = f"_{cond_suffix}_{fit_on}" if cond_suffix else f"_{fit_on}"
    
    # Load human data
    config = load_experiment_config(experiment)
    stim_data = prepare_stimuli_for_models(experiment)
    learning_criterion = {'min_correct': 5, 'total_items': 7}
    human_data = load_human_data(experiment, phase='test',
                                 learning_criterion=learning_criterion)
    
    # Prepare data for plotting
    items = []
    human_probs = []
    diva_probs = []
    gcm_probs = []
    item_types = []
    
    for item_id in stim_data['test_ids']:
        if item_id in human_data:
            items.append(item_id)
            human_probs.append(human_data[item_id]['p_cat0'])
            diva_probs.append(diva_results['predictions'][item_id][0])
            gcm_probs.append(gcm_results['predictions'][item_id][0])
            
            # Determine item type
            if item_id.startswith('A'):
                item_types.append('A')
            elif item_id.startswith('NotA'):
                item_types.append('NotA')
            elif item_id.startswith('X'):
                item_types.append('X')
            elif item_id.startswith('Y'):
                item_types.append('Y')
            elif item_id.startswith('Alpha'):
                item_types.append('Alpha')
            elif item_id.startswith('Beta'):
                item_types.append('Beta')
            elif item_id.startswith('T'):
                item_types.append('Transfer')
            else:
                item_types.append('Other')
    
    human_probs = np.array(human_probs)
    diva_probs = np.array(diva_probs)
    gcm_probs = np.array(gcm_probs)
    
    # Create output directory
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    
    # 1. Scatter plot: Predicted vs Observed
    fig, axes = plt.subplots(1, 2, figsize=(12, 5))
    
    # DIVA
    axes[0].scatter(human_probs, diva_probs, alpha=0.6, s=80, color='red', edgecolors='black')
    axes[0].plot([0, 1], [0, 1], 'k--', linewidth=1, alpha=0.5)
    axes[0].set_xlabel('Human P(Category 0)', fontsize=12)
    axes[0].set_ylabel('Model P(Category 0)', fontsize=12)
    axes[0].set_title(f'DIVA (MSE = {diva_results["mse"]:.4f})', fontsize=14)
    axes[0].set_xlim(-0.05, 1.05)
    axes[0].set_ylim(-0.05, 1.05)
    axes[0].grid(True, alpha=0.3)
    axes[0].set_aspect('equal')
    
    # GCM
    axes[1].scatter(human_probs, gcm_probs, alpha=0.6, s=80, color='gold', edgecolors='black')
    axes[1].plot([0, 1], [0, 1], 'k--', linewidth=1, alpha=0.5)
    axes[1].set_xlabel('Human P(Category 0)', fontsize=12)
    axes[1].set_ylabel('Model P(Category 0)', fontsize=12)
    axes[1].set_title(f'GCM (MSE = {gcm_results["mse"]:.4f})', fontsize=14)
    axes[1].set_xlim(-0.05, 1.05)
    axes[1].set_ylim(-0.05, 1.05)
    axes[1].grid(True, alpha=0.3)
    axes[1].set_aspect('equal')
    
    plt.tight_layout()
    fig.savefig(output_path / f'fitting_scatter{base_suffix}.pdf', bbox_inches='tight')
    fig.savefig(output_path / f'fitting_scatter{base_suffix}.png', dpi=300, bbox_inches='tight')
    plt.close()
    
    # 2. Bar chart by item type
    df = pd.DataFrame({
        'item': items,
        'item_type': item_types,
        'human': human_probs,
        'diva': diva_probs,
        'gcm': gcm_probs
    })
    
    # Group by item type
    type_summary = df.groupby('item_type')[['human', 'diva', 'gcm']].mean()
    
    fig, ax = plt.subplots(figsize=(10, 6))
    x = np.arange(len(type_summary))
    width = 0.25
    
    ax.bar(x - width, type_summary['human'], width, label='Human', 
           color='gray', edgecolor='black')
    ax.bar(x, type_summary['diva'], width, label='DIVA',
           color='red', alpha=0.7, edgecolor='black')
    ax.bar(x + width, type_summary['gcm'], width, label='GCM',
           color='gold', alpha=0.7, edgecolor='black')
    
    ax.set_xlabel('Item Type', fontsize=12)
    ax.set_ylabel('P(Category 0)', fontsize=12)
    ax.set_title('Model Predictions by Item Type', fontsize=14)
    ax.set_xticks(x)
    ax.set_xticklabels(type_summary.index, fontsize=11)
    ax.legend(fontsize=11)
    ax.grid(True, axis='y', alpha=0.3)
    ax.set_ylim(0, 1)
    
    plt.tight_layout()
    fig.savefig(output_path / f'fitting_bars{base_suffix}.pdf', bbox_inches='tight')
    fig.savefig(output_path / f'fitting_bars{base_suffix}.png', dpi=300, bbox_inches='tight')
    plt.close()
    
    # 3. Save detailed CSV
    df['diva_error'] = (df['diva'] - df['human']) ** 2
    df['gcm_error'] = (df['gcm'] - df['human']) ** 2
    df.to_csv(output_path / f'fitting_predictions{base_suffix}.csv', index=False)
    
    # 4. Calculate statistics
    # MSE for critical items only
    critical_items = config['critical_items']
    critical_df = df[df['item'].isin(critical_items)]
    diva_mse_critical = critical_df['diva_error'].mean()
    gcm_mse_critical = critical_df['gcm_error'].mean()
    
    # MSE for transfer items only (X, Y, or T items)
    transfer_item_ids = [id for id in df['item'] 
                        if id.startswith('X') or id.startswith('Y') or id.startswith('T')]
    transfer_df = df[df['item'].isin(transfer_item_ids)]
    diva_mse_transfer = transfer_df['diva_error'].mean() if len(transfer_df) > 0 else np.nan
    gcm_mse_transfer = transfer_df['gcm_error'].mean() if len(transfer_df) > 0 else np.nan
    
    comparison = {
        'diva': {
            'mse_fit': float(diva_results['mse']),  # What we optimized
            'mse_all': float(diva_results['mse_all']),  # Full evaluation
            'mse_train': float(diva_results['mse_train']),  # Training items
            'mse_critical': float(diva_mse_critical),
            'mse_transfer': float(diva_mse_transfer),
            'best_params': diva_results['best_params'],
            'method': diva_results['method'],
            'fit_on': diva_results.get('fit_on', 'all')
        },
        'gcm': {
            'mse_fit': float(gcm_results['mse']),  # What we optimized
            'mse_all': float(gcm_results['mse_all']),  # Full evaluation
            'mse_train': float(gcm_results['mse_train']),  # Training items
            'mse_critical': float(gcm_mse_critical),
            'mse_transfer': float(gcm_mse_transfer),
            'best_params': gcm_results['best_params'],
            'method': gcm_results['method'],
            'fit_on': gcm_results.get('fit_on', 'all')
        },
        'winner': 'DIVA' if diva_results['mse_all'] < gcm_results['mse_all'] else 'GCM',
        'mse_difference': float(abs(diva_results['mse_all'] - gcm_results['mse_all']))
    }
    
    # 5. Save text summary
    with open(output_path / f'fitting_summary{base_suffix}.txt', 'w') as f:
        f.write("=" * 80 + "\n")
        f.write("MODEL FITTING SUMMARY\n")
        f.write("=" * 80 + "\n\n")
        
        f.write(f"Experiment: {experiment.upper()}\n")
        f.write(f"Fit on: {fit_on}\n")
        f.write(f"Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n\n")
        
        f.write("-" * 80 + "\n")
        f.write("DIVA RESULTS\n")
        f.write("-" * 80 + "\n")
        f.write(f"Optimization method: {diva_results['method']}\n")
        f.write(f"Best parameters: {format_parameter_string(diva_results['best_params'])}\n")
        f.write(f"MSE (fit objective): {diva_results['mse']:.6f}\n")
        f.write(f"MSE (all items): {diva_results['mse_all']:.6f}\n")
        f.write(f"MSE (training items): {diva_results['mse_train']:.6f}\n")
        f.write(f"MSE (transfer items): {diva_mse_transfer:.6f}\n")
        f.write(f"MSE (critical items): {diva_mse_critical:.6f}\n\n")
        
        f.write("-" * 80 + "\n")
        f.write("GCM RESULTS\n")
        f.write("-" * 80 + "\n")
        f.write(f"Optimization method: {gcm_results['method']}\n")
        f.write(f"Best parameters: {format_parameter_string(gcm_results['best_params'])}\n")
        f.write(f"MSE (fit objective): {gcm_results['mse']:.6f}\n")
        f.write(f"MSE (all items): {gcm_results['mse_all']:.6f}\n")
        f.write(f"MSE (training items): {gcm_results['mse_train']:.6f}\n")
        f.write(f"MSE (transfer items): {gcm_mse_transfer:.6f}\n")
        f.write(f"MSE (critical items): {gcm_mse_critical:.6f}\n\n")
        
        f.write("-" * 80 + "\n")
        f.write("MODEL COMPARISON\n")
        f.write("-" * 80 + "\n")
        f.write(f"Better fit (all items MSE): {comparison['winner']}\n")
        f.write(f"MSE difference: {comparison['mse_difference']:.6f}\n\n")
        
        f.write("Interpretation:\n")
        if comparison['winner'] == 'DIVA':
            f.write("  DIVA provides a better fit to human data, suggesting that\n")
            f.write("  participants extracted and utilized the correlational structure\n")
            f.write("  in the category (coherence-based learning).\n")
        else:
            f.write("  GCM provides a better fit to human data, suggesting that\n")
            f.write("  participants relied primarily on similarity to specific exemplars\n")
            f.write("  rather than abstracting correlational structure.\n")
        
        f.write("\n" + "=" * 80 + "\n")
    
    print(f"Comparison saved to: {output_dir}")
    
    return comparison


# ============================================================================
# MAIN
# ============================================================================

def main():
    parser = argparse.ArgumentParser(description='Fit models to human data')
    parser.add_argument('--experiment', type=str, required=True,
                       choices=['exp2', 'exp3', 'exp3_cond1', 'exp3_cond2'],
                       help='Which experiment to fit')
    parser.add_argument('--models', type=str, nargs='+', 
                       choices=['diva', 'gcm', 'both'],
                       default=['both'],
                       help='Which models to fit (default: both)')
    parser.add_argument('--method', type=str, default=None,
                       help='Optimization method (default: cmaes for DIVA, nelder-mead for GCM)')
    parser.add_argument('--n_reps', type=int, default=50,
                       help='DIVA replications per evaluation (default: 50)')
    parser.add_argument('--seed', type=int, default=42,
                       help='Random seed')
    parser.add_argument('--output_dir', type=str, default=None,
                       help='Output directory (default: {experiment}_data/modeling/posthoc)')
    parser.add_argument('--use_response_scaling', action='store_true',
                       help='Enable response scaling (beta for DIVA, phi for GCM)')
    
    args = parser.parse_args()
    
    # Handle 'both' in models list
    if 'both' in args.models:
        args.models = ['diva', 'gcm']
    
    # Handle exp3: fit both conditions
    if args.experiment == 'exp3':
        experiments = ['exp3_cond1', 'exp3_cond2']
    else:
        experiments = [args.experiment]
    
    # Set default methods if not specified
    diva_method = args.method if args.method else 'cmaes'
    gcm_method = args.method if args.method else 'nelder-mead'
    
    # Determine scaling suffix for filenames
    scaling_suffix = '_scaled' if args.use_response_scaling else '_noscale'
    
    # Loop over fit_on options
    fit_on_options = ['all', 'train_only']
    
    for fit_on in fit_on_options:
        print(f"\n{'#'*80}")
        print(f"# FITTING MODE: {fit_on.upper()}")
        print(f"{'#'*80}\n")
        
        # Loop over experiments (conditions)
        for exp in experiments:
            print(f"\n{'='*80}")
            print(f"FITTING {exp.upper()} (fit_on={fit_on})")
            print(f"{'='*80}\n")
            
            # Set output directory with posthoc subdirectory
            if args.output_dir is None:
                if exp.startswith('exp3'):
                    exp_dir = 'single_cat_diag_data'
                else:
                    exp_dir = 'globloc_data'
                output_dir = f'{exp_dir}/modeling/posthoc'
            else:
                output_dir = args.output_dir
            
            # Fit models
            diva_results = None
            gcm_results = None
            
            if 'diva' in args.models:
                diva_results = fit_diva(exp, method=diva_method,
                                       n_reps=args.n_reps, seed=args.seed,
                                       fit_on=fit_on, use_response_scaling=args.use_response_scaling)
                # Include condition, fit_on, and scaling in filename
                cond_suffix = exp.split('_')[-1] if 'cond' in exp else ''
                filename = f'fitting_diva_{cond_suffix}_{fit_on}{scaling_suffix}' if cond_suffix else f'fitting_diva_{fit_on}{scaling_suffix}'
                save_results(diva_results, exp, output_dir, filename)
            
            if 'gcm' in args.models:
                gcm_results = fit_gcm(exp, method=gcm_method,
                                     seed=args.seed, fit_on=fit_on,
                                     use_response_scaling=args.use_response_scaling)
                # Include condition, fit_on, and scaling in filename
                cond_suffix = exp.split('_')[-1] if 'cond' in exp else ''
                filename = f'fitting_gcm_{cond_suffix}_{fit_on}{scaling_suffix}' if cond_suffix else f'fitting_gcm_{fit_on}{scaling_suffix}'
                save_results(gcm_results, exp, output_dir, filename)
            
            # Compare models if both were fit
            if diva_results and gcm_results:
                comparison = compare_models(diva_results, gcm_results, exp, output_dir)
                # Include condition, fit_on, and scaling in filename
                cond_suffix = exp.split('_')[-1] if 'cond' in exp else ''
                filename = f'fitting_comparison_{cond_suffix}_{fit_on}{scaling_suffix}' if cond_suffix else f'fitting_comparison_{fit_on}{scaling_suffix}'
                save_results(comparison, exp, output_dir, filename)
    
    print("\n" + "="*80)
    print("MODEL FITTING COMPLETE!")
    print("="*80)


if __name__ == '__main__':
    main()
