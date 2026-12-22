"""DIVA single-category variant — autoencoder with threshold.

For single-category learning (e.g., Experiment 3 Condition 1), where
only one category (A) has training exemplars. Instead of two competing
decoder channels, uses a single autoencoder that reconstructs A items.

ARCHITECTURE:
    input (+bias) --[iw encoder]--> shared hidden (+bias)
        --[ow decoder]--> reconstruction
    
    Reconstruction error (SSE) determines category membership via threshold:
    - If SSE < threshold: classify as A
    - If SSE >= threshold: classify as NotA

PARAMETERS:
    - n_hid: number of hidden units
    - lr: learning rate
    - wr: weight initialization range
    - beta: feature focusing (weights features in SSE)
    - threshold: decision boundary on reconstruction error
    
USAGE:
    Similar to diva.py but with single channel:
    - init() returns {'iw': encoder, 'ow': decoder} (single channel)
    - trial() trains on A items only
    - response() returns [p_notA, p_A] based on threshold
"""

import numpy as np

# Use same defaults as canonical DIVA, but add threshold
DEFAULTS = dict(n_hid=4, lr=.15, wr=1.0, wc=0.0, beta=0.0,
                activation='sigmoid', coding='pm1', init='uniform',
                out_act='linear', threshold=0.1)


def _cfg(cfg):
    return {**DEFAULTS, **(cfg or {})}


# Import shared helper functions from diva.py
from diva import _sig, ACT, encode, decode_tgt


def get_wts(n_feat, n_hid, rng, wr=1.0, wc=0.0, init='uniform'):
    """Initial weight draw for single-channel autoencoder.
    
    Args:
        n_feat: number of input features
        n_hid: number of hidden units
        rng: numpy random generator
        wr: weight range (half-width for uniform, sd for normal)
        wc: weight center
        init: 'uniform', 'normal', or 'xavier'
    
    Returns:
        (iw, ow) where:
            iw: (n_feat+1) x n_hid encoder weights
            ow: (n_hid+1) x n_feat decoder weights (single channel)
    """
    if init == 'normal':
        return (wc + wr * rng.standard_normal((n_feat + 1, n_hid)),
                wc + wr * rng.standard_normal((n_hid + 1, n_feat)))
    if init == 'xavier':
        e = (6. / (n_feat + 1 + n_hid)) ** .5
        d = (6. / (n_hid + 1 + n_feat)) ** .5
        return ((rng.random((n_feat + 1, n_hid)) * 2 - 1) * e,
                (rng.random((n_hid + 1, n_feat)) * 2 - 1) * d)
    return (wc + wr * (rng.random((n_feat + 1, n_hid)) * 2 - 1),
            wc + wr * (rng.random((n_hid + 1, n_feat)) * 2 - 1))


def init(rng, cfg):
    """Initialize single-channel autoencoder for 3-feature stimuli.
    
    Args:
        rng: numpy random generator
        cfg: config dict with n_hid, wr, wc, init
    
    Returns:
        {'iw': encoder_weights, 'ow': decoder_weights}
    """
    cfg = _cfg(cfg)
    iw, ow = get_wts(3, cfg['n_hid'], rng, cfg['wr'], cfg['wc'], cfg['init'])
    return {'iw': iw, 'ow': ow}


def forward(in_wts, out_wts, x, act, oact=None):
    """Forward pass through autoencoder.
    
    Args:
        in_wts: encoder weights (n_feat+1) x n_hid
        out_wts: decoder weights (n_hid+1) x n_feat
        x: input stimulus (n_feat,)
        act: hidden activation function
        oact: output activation function (default: same as act)
    
    Returns:
        (reconstruction, h, h_raw, ins) for backprop
    """
    if oact is None:
        oact = act
    ins = np.concatenate([[1.0], x])
    h_raw = ins @ in_wts
    h = np.concatenate([[1.0], act(h_raw)])
    reconstruction = oact(h @ out_wts)
    return reconstruction, h, h_raw, ins


def backprop(out_w, in_wts, out_act, tgt, h, h_raw, ins, lr, act_g):
    """Backprop for single-channel autoencoder.
    
    Args:
        out_w: decoder weights (n_hid+1) x n_feat
        in_wts: encoder weights (n_feat+1) x n_hid
        out_act: reconstruction output
        tgt: target (rescaled input)
        h: hidden activations with bias
        h_raw: hidden preactivations
        ins: input with bias
        lr: learning rate
        act_g: hidden activation derivative
    """
    d_out = 2 * (out_act - tgt)
    d_hid = (d_out @ out_w.T)[1:] * act_g(h_raw)
    out_w -= lr * (h[:, None] @ d_out[None])
    in_wts -= lr * (ins[:, None] @ d_hid[None])


def trial(params, x, cfg):
    """One training trial on a single A item.
    
    Args:
        params: {'iw': encoder, 'ow': decoder}
        x: input stimulus (already encoded)
        cfg: config dict
    """
    cfg = _cfg(cfg)
    act, act_g = ACT[cfg['activation']]
    oact = (lambda z: z) if cfg.get('out_act') == 'linear' else act
    
    reconstruction, h, h_raw, ins = forward(params['iw'], params['ow'], x, act, oact)
    backprop(params['ow'], params['iw'], reconstruction,
             decode_tgt(x, cfg['coding'], cfg['activation'], cfg['out_act']),
             h, h_raw, ins, cfg['lr'], act_g)


def compute_sse(params, x, cfg, use_response_scaling=True):
    """Compute reconstruction error (SSE) for a stimulus with optional focusing.
    
    Args:
        params: {'iw': encoder, 'ow': decoder}
        x: input stimulus (already encoded)
        cfg: config dict
        use_response_scaling: if False, beta is ignored (uniform weights)
    
    Returns:
        SSE (scalar) - lower means better reconstruction
    """
    cfg = _cfg(cfg)
    act, _ = ACT[cfg['activation']]
    oact = (lambda z: z) if cfg.get('out_act') == 'linear' else act
    
    reconstruction, _, _, _ = forward(params['iw'], params['ow'], x, act, oact)
    target = decode_tgt(x, cfg['coding'], cfg['activation'], cfg['out_act'])
    
    # Feature-weighted SSE (with focusing if beta > 0 and use_response_scaling=True)
    err = np.maximum((reconstruction - target) ** 2, 1e-7)
    
    if use_response_scaling and cfg['beta'] > 0:
        # Focus on high-error features (adaptive weighting)
        # Features with higher reconstruction error get MORE weight
        # This makes the model more sensitive to features that violate the learned pattern
        # 
        # Interpretation: beta controls how much we penalize poorly-reconstructed features
        # - beta = 0: uniform weights (all features equally important)
        # - beta > 0: focus on high-error features (diagnostic of non-membership)
        # - beta → ∞: only the worst-reconstructed feature matters
        fw = err ** cfg['beta']
        fw = fw / fw.sum()  # Normalize to sum to 1
    else:
        # Uniform weights (no focusing)
        fw = np.ones(len(err)) / len(err)
    
    return (err * fw).sum()


def response(params, x, cfg, use_response_scaling=True):
    """Classify stimulus based on reconstruction error threshold.
    
    Args:
        params: {'iw': encoder, 'ow': decoder}
        x: input stimulus (already encoded)
        cfg: config dict (must include 'threshold')
        use_response_scaling: if False, beta is ignored
    
    Returns:
        [p_notA, p_A] - probabilities for NotA and A categories
    """
    cfg = _cfg(cfg)
    sse = compute_sse(params, x, cfg, use_response_scaling)
    
    # Threshold decision: SSE < threshold → A, else NotA
    if sse < cfg['threshold']:
        return np.array([0.0, 1.0])  # Classify as A
    else:
        return np.array([1.0, 0.0])  # Classify as NotA


def get_typicality(params, x, cfg, use_response_scaling=True):
    """Get typicality rating based on reconstruction quality.
    
    Lower SSE = better reconstruction = more typical.
    
    Args:
        params: {'iw': encoder, 'ow': decoder}
        x: input stimulus (already encoded)
        cfg: config dict
        use_response_scaling: if False, beta is ignored
    
    Returns:
        typicality score (lower SSE = higher typicality)
    """
    cfg = _cfg(cfg)
    sse = compute_sse(params, x, cfg, use_response_scaling)
    # Return negative SSE so higher values = more typical
    return -sse
