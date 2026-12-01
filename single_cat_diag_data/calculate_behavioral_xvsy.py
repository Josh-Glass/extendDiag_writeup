"""Calculate behavioral X - Y difference scores for Experiment 3.

Computes the mean difference in P(Alpha) responses between X items
(on Alpha diagonal) and Y items (parallel diagonal) for subjects who
met the learning criterion.

This provides the behavioral benchmark to compare against model predictions.
"""

import pandas as pd
import numpy as np

# Learning criterion: 5/7 correct on trained A items at test (71.4%)
LEARNING_CRITERION = 5
TOTAL_TRAINED_A = 7

def calculate_xvsy_difference(condition):
    """Calculate X - Y difference for one condition.
    
    Args:
        condition: 1 (generative) or 2 (classification)
    
    Returns:
        dict with behavioral statistics
    """
    # Load test data
    test_file = f'single_cat_diag_data/condition_{condition}_testPhase.csv'
    df = pd.read_csv(test_file)
    
    # Identify trained A items (A1-A7)
    trained_a_items = [f'A{i}' for i in range(1, 8)]
    
    # Calculate per-subject accuracy on trained A items
    train_df = df[df['stimId'].isin(trained_a_items)]
    subject_acc = train_df.groupby('subject_id')['accuracy'].sum()
    
    # Keep only subjects meeting criterion (5/7 or better)
    passing_subjects = subject_acc[subject_acc >= LEARNING_CRITERION].index
    df_learners = df[df['subject_id'].isin(passing_subjects)]
    
    print(f"\nCondition {condition}:")
    print(f"  Total subjects: {df['subject_id'].nunique()}")
    print(f"  Learners (≥{LEARNING_CRITERION}/{TOTAL_TRAINED_A}): {len(passing_subjects)}")
    print(f"  Retention rate: {100*len(passing_subjects)/df['subject_id'].nunique():.1f}%")
    
    # Get X and Y items
    x_items = [f'X{i}' for i in range(1, 7)]
    y_items = [f'Y{i}' for i in range(1, 7)]
    
    # Calculate per-subject mean P(Alpha) for X and Y
    x_df = df_learners[df_learners['stimId'].isin(x_items)]
    y_df = df_learners[df_learners['stimId'].isin(y_items)]
    
    # Map responses to 1 (Alpha) or 0 (NotA)
    x_df['alpha_response'] = (x_df['response'] == 'a').astype(int)
    y_df['alpha_response'] = (y_df['response'] == 'a').astype(int)
    
    # Per-subject means
    x_by_subj = x_df.groupby('subject_id')['alpha_response'].mean()
    y_by_subj = y_df.groupby('subject_id')['alpha_response'].mean()
    
    # Align subjects (in case any are missing data)
    common_subjects = x_by_subj.index.intersection(y_by_subj.index)
    x_by_subj = x_by_subj[common_subjects]
    y_by_subj = y_by_subj[common_subjects]
    
    # Calculate difference scores
    diff_by_subj = x_by_subj - y_by_subj
    
    # Aggregate statistics
    mean_x = x_by_subj.mean()
    mean_y = y_by_subj.mean()
    mean_diff = diff_by_subj.mean()
    sd_diff = diff_by_subj.std()
    
    print(f"  Mean P(Alpha|X): {mean_x:.4f}")
    print(f"  Mean P(Alpha|Y): {mean_y:.4f}")
    print(f"  Mean difference (X - Y): {mean_diff:.4f}")
    print(f"  SD of difference: {sd_diff:.4f}")
    print(f"  N subjects in analysis: {len(common_subjects)}")
    
    return {
        'condition': condition,
        'n_total': df['subject_id'].nunique(),
        'n_learners': len(passing_subjects),
        'retention_rate': len(passing_subjects) / df['subject_id'].nunique(),
        'mean_p_alpha_x': float(mean_x),
        'mean_p_alpha_y': float(mean_y),
        'mean_diff': float(mean_diff),
        'sd_diff': float(sd_diff),
        'n_subjects': len(common_subjects),
        'diff_by_subject': diff_by_subj.to_dict()
    }


def main():
    """Calculate and save behavioral benchmarks for both conditions."""
    print("=" * 80)
    print("BEHAVIORAL X - Y DIFFERENCE SCORES")
    print("=" * 80)
    
    results = {}
    for condition in [1, 2]:
        results[f'condition_{condition}'] = calculate_xvsy_difference(condition)
    
    # Save results
    import json
    output_file = 'single_cat_diag_data/behavioral_xvsy.json'
    with open(output_file, 'w') as f:
        json.dump(results, f, indent=2)
    
    print(f"\n{'=' * 80}")
    print(f"Results saved to: {output_file}")
    print("=" * 80)
    
    # Print summary for writeup
    print("\n" + "=" * 80)
    print("SUMMARY FOR WRITEUP")
    print("=" * 80)
    for cond_name, res in results.items():
        cond_num = res['condition']
        cond_label = "Generative Study" if cond_num == 1 else "Classification"
        print(f"\n{cond_label} (Condition {cond_num}):")
        print(f"  Behavioral difference (X - Y): {res['mean_diff']:.3f} (SD = {res['sd_diff']:.3f})")
        print(f"  This value should appear as a vertical line in the density plot.")


if __name__ == '__main__':
    main()
