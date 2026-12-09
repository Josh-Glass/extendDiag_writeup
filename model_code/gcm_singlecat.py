"""GCM single-category variant — exemplar model with threshold.

For single-category learning (e.g., Experiment 3 Condition 1), where
only one category (A) has training exemplars. Instead of computing
relative similarity to two categories, computes absolute similarity
to A exemplars and applies a threshold.

ARCHITECTURE:
    - Exemplars: A items only
    - Similarity: city-block distance with attention weights
    - Activation: summed similarity to A exemplars
    - Response: threshold on activation
        * If activation > threshold: classify as A
        * If activation <= threshold: classify as NotA

PARAMETERS:
    - c: specificity (inverse of generalization gradient)
    - r: distance metric (1 = city-block, 2 = euclidean)
    - phi: response scaling (controls activation sharpness)
    - w1, w2: attention weights (must sum to 1)
    - threshold: decision boundary on activation
    
USAGE:
    Similar to gcm.py but with single category:
    - build_params() takes only A exemplars
    - response() returns [p_notA, p_A] based on threshold
"""

import numpy as np


def pdist(a1, a2, r, **kwargs):
    """Minkowski pairwise distance (same as gcm.py)."""
    attention_weights = kwargs.get('attention_weights', 
                                   np.ones([1, a1.shape[1]]) / a1.shape[1])
    
    a1_tiled = np.tile(a1, a2.shape[0]).reshape(a1.shape[0], a2.shape[0], a1.shape[1])
    a2_tiled = np.repeat([a2], a1.shape[0], axis=0)
    
    distances = np.power(
        np.sum(
            np.multiply(
                attention_weights,
                np.abs(a1_tiled - a2_tiled) ** r
            ),
            axis=2,
        ),
        1/r
    )
    
    return distances


def compute_activation(model, inputs, exemplars, c, r, phi):
    """Compute summed similarity activation to A exemplars.
    
    Args:
        model: dict with 'attention_weights'
        inputs: (n_test, n_features) test stimuli
        exemplars: (n_train, n_features) A exemplars only
        c: specificity parameter
        r: distance metric (1 = city-block)
        phi: response scaling
    
    Returns:
        (n_test,) array of activation scores
    """
    distances = pdist(inputs, exemplars, r, 
                     attention_weights=model['attention_weights'])
    
    # Similarity to each exemplar
    similarities = np.exp(-c * distances)
    
    # Sum across exemplars, scale by phi
    activation = phi * similarities.sum(axis=1)
    
    return activation


def response(model, inputs, exemplars, c, r, phi, threshold):
    """Classify stimuli based on activation threshold.
    
    Args:
        model: dict with 'attention_weights'
        inputs: (n_test, n_features) test stimuli
        exemplars: (n_train, n_features) A exemplars only
        c: specificity parameter
        r: distance metric (1 = city-block)
        phi: response scaling
        threshold: decision boundary
    
    Returns:
        (n_test, 2) array of [p_notA, p_A] probabilities
    """
    activation = compute_activation(model, inputs, exemplars, c, r, phi)
    
    # Threshold decision: activation > threshold → A, else NotA
    probs = np.zeros((len(inputs), 2))
    probs[:, 1] = (activation > threshold).astype(float)  # P(A)
    probs[:, 0] = 1 - probs[:, 1]  # P(NotA)
    
    return probs


def get_typicality(model, inputs, exemplars, c, r, phi):
    """Get typicality ratings based on activation.
    
    Higher activation = more similar to A exemplars = more typical.
    
    Args:
        model: dict with 'attention_weights'
        inputs: (n_test, n_features) test stimuli
        exemplars: (n_train, n_features) A exemplars only
        c: specificity parameter
        r: distance metric (1 = city-block)
        phi: response scaling
    
    Returns:
        (n_test,) array of typicality scores
    """
    return compute_activation(model, inputs, exemplars, c, r, phi)


def build_params(num_features, w1, w2):
    """Build parameter dict for single-category GCM.
    
    Args:
        num_features: number of stimulus features
        w1, w2: attention weights (must sum to 1)
    
    Returns:
        dict with 'attention_weights'
    """
    return {
        'attention_weights': np.array([[w1, w2]])
    }
