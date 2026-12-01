"""Statistical analysis of X - Y difference scores against zero.

Tests whether the difference score is significantly greater than zero
(coherence-based generalization prediction) and whether conditions differ.
"""

import pandas as pd
import numpy as np
from scipy import stats
import json

# Learning criterion
LEARNING_CRITERION = 5
TOTAL_TRAINED_A = 7


def load_and_filter_subjects(condition):
    """Load test data and filter to learners only."""
    test_file = f'single_cat_diag_data/condition_{condition}_testPhase.csv'
    df = pd.read_csv(test_file)
    
    # Identify trained A items
    trained_a_items = [f'A{i}' for i in range(1, 8)]
    
    # Calculate per-subject accuracy on trained A items
    train_df = df[df['stimId'].isin(trained_a_items)]
    subject_acc = train_df.groupby('subject_id')['accuracy'].sum()
    
    # Keep only subjects meeting criterion
    passing_subjects = subject_acc[subject_acc >= LEARNING_CRITERION].index
    df_learners = df[df['subject_id'].isin(passing_subjects)]
    
    return df_learners, passing_subjects


def calculate_difference_scores(condition):
    """Calculate per-subject X - Y difference scores."""
    df_learners, passing_subjects = load_and_filter_subjects(condition)
    
    # Get X and Y items
    x_items = [f'X{i}' for i in range(1, 7)]
    y_items = [f'Y{i}' for i in range(1, 7)]
    
    # Calculate per-subject mean P(Alpha) for X and Y
    x_df = df_learners[df_learners['stimId'].isin(x_items)].copy()
    y_df = df_learners[df_learners['stimId'].isin(y_items)].copy()
    
    # Map responses to 1 (Alpha) or 0 (NotA)
    x_df['alpha_response'] = (x_df['response'] == 'a').astype(int)
    y_df['alpha_response'] = (y_df['response'] == 'a').astype(int)
    
    # Per-subject means
    x_by_subj = x_df.groupby('subject_id')['alpha_response'].mean()
    y_by_subj = y_df.groupby('subject_id')['alpha_response'].mean()
    
    # Align subjects
    common_subjects = x_by_subj.index.intersection(y_by_subj.index)
    x_by_subj = x_by_subj[common_subjects]
    y_by_subj = y_by_subj[common_subjects]
    
    # Calculate difference scores
    diff_by_subj = x_by_subj - y_by_subj
    
    return diff_by_subj, x_by_subj, y_by_subj


def cohens_d_one_sample(data, mu=0):
    """Cohen's d for one-sample test against mu."""
    return (data.mean() - mu) / data.std()


def cohens_d_independent(data1, data2):
    """Cohen's d for independent samples."""
    n1, n2 = len(data1), len(data2)
    var1, var2 = data1.var(), data2.var()
    pooled_std = np.sqrt(((n1 - 1) * var1 + (n2 - 1) * var2) / (n1 + n2 - 2))
    return (data1.mean() - data2.mean()) / pooled_std


def main():
    """Run statistical tests on difference scores and save results."""
    
    print("=" * 80)
    print("DIFFERENCE SCORE ANALYSIS: X - Y")
    print(f"Analysis Date: {pd.Timestamp.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 80)
    
    # Load data for both conditions
    diff_cond1, x_cond1, y_cond1 = calculate_difference_scores(1)
    diff_cond2, x_cond2, y_cond2 = calculate_difference_scores(2)
    
    print(f"\nSample Sizes (≥{LEARNING_CRITERION}/{TOTAL_TRAINED_A} accuracy on trained items at test):")
    print(f"  Generative Study Condition: n = {len(diff_cond1)}")
    print(f"  Classification Condition: n = {len(diff_cond2)}")
    
    # ========================================================================
    # TEST 1: One-sample t-tests against zero (coherence prediction)
    # ========================================================================
    
    print("\n" + "=" * 80)
    print("ONE-SAMPLE T-TESTS: Difference Score vs Zero")
    print("=" * 80)
    print("\nH0: mean(X - Y) = 0 (no coherence-based generalization)")
    print("H1: mean(X - Y) > 0 (coherence-based generalization)\n")
    
    # Condition 1: Generative Study
    t_stat_c1, p_val_c1_two = stats.ttest_1samp(diff_cond1, 0)
    p_val_c1 = p_val_c1_two / 2 if t_stat_c1 > 0 else 1 - p_val_c1_two / 2  # One-tailed
    d_c1 = cohens_d_one_sample(diff_cond1, 0)
    
    print("Generative Study Condition:")
    print(f"  Mean difference (X - Y): {diff_cond1.mean():.4f}")
    print(f"  SD: {diff_cond1.std():.4f}")
    print(f"  One-sample t-test: t({len(diff_cond1)-1}) = {t_stat_c1:.3f}, p = {p_val_c1:.4f} (one-tailed)")
    print(f"  Cohen's d = {d_c1:.3f}")
    print(f"  Interpretation: {'Significant' if p_val_c1 < 0.05 else 'Not significant'} evidence for coherence-based generalization")
    
    # Condition 2: Classification
    t_stat_c2, p_val_c2_two = stats.ttest_1samp(diff_cond2, 0)
    p_val_c2 = p_val_c2_two / 2 if t_stat_c2 > 0 else 1 - p_val_c2_two / 2  # One-tailed
    d_c2 = cohens_d_one_sample(diff_cond2, 0)
    
    print(f"\nClassification Condition:")
    print(f"  Mean difference (X - Y): {diff_cond2.mean():.4f}")
    print(f"  SD: {diff_cond2.std():.4f}")
    print(f"  One-sample t-test: t({len(diff_cond2)-1}) = {t_stat_c2:.3f}, p = {p_val_c2:.4f} (one-tailed)")
    print(f"  Cohen's d = {d_c2:.3f}")
    print(f"  Interpretation: {'Significant' if p_val_c2 < 0.05 else 'Not significant'} evidence for coherence-based generalization")
    
    # ========================================================================
    # TEST 2: Independent samples t-test comparing conditions
    # ========================================================================
    
    print("\n" + "=" * 80)
    print("INDEPENDENT SAMPLES T-TEST: Comparing Conditions")
    print("=" * 80)
    print("\nH0: mean_diff_cond1 = mean_diff_cond2 (no learning mode effect)")
    print("H1: mean_diff_cond1 ≠ mean_diff_cond2 (learning mode affects coherence)\n")
    
    t_between, p_between = stats.ttest_ind(diff_cond1, diff_cond2)
    d_between = cohens_d_independent(diff_cond1, diff_cond2)
    
    print("Difference Scores (Generative Study vs Classification):")
    print(f"  Generative Study mean: {diff_cond1.mean():.4f}")
    print(f"  Classification mean: {diff_cond2.mean():.4f}")
    print(f"  Independent t-test: t({len(diff_cond1) + len(diff_cond2) - 2}) = {t_between:.3f}, p = {p_between:.4f}")
    print(f"  Cohen's d = {d_between:.3f}")
    print(f"  Interpretation: {'Significant' if p_between < 0.05 else 'Not significant'} difference between conditions")
    
    # ========================================================================
    # Save results
    # ========================================================================
    
    output_file = 'single_cat_diag_data/writeup_textfiles/difference_score_analysis.txt'
    with open(output_file, 'w') as f:
        f.write("=" * 80 + "\n")
        f.write("DIFFERENCE SCORE ANALYSIS: X - Y\n")
        f.write(f"Analysis Date: {pd.Timestamp.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write("=" * 80 + "\n\n")
        
        f.write(f"Sample Sizes (≥{LEARNING_CRITERION}/{TOTAL_TRAINED_A} accuracy on trained items at test):\n")
        f.write(f"  Generative Study Condition: n = {len(diff_cond1)}\n")
        f.write(f"  Classification Condition: n = {len(diff_cond2)}\n\n")
        
        f.write("=" * 80 + "\n")
        f.write("ONE-SAMPLE T-TESTS: Difference Score vs Zero\n")
        f.write("=" * 80 + "\n\n")
        f.write("H0: mean(X - Y) = 0 (no coherence-based generalization)\n")
        f.write("H1: mean(X - Y) > 0 (coherence-based generalization)\n\n")
        
        f.write("Generative Study Condition:\n")
        f.write(f"  Mean difference (X - Y): {diff_cond1.mean():.4f}\n")
        f.write(f"  SD: {diff_cond1.std():.4f}\n")
        f.write(f"  One-sample t-test: t({len(diff_cond1)-1}) = {t_stat_c1:.3f}, p = {p_val_c1:.4f} (one-tailed)\n")
        f.write(f"  Cohen's d = {d_c1:.3f}\n")
        f.write(f"  Interpretation: {'Significant' if p_val_c1 < 0.05 else 'Not significant'} evidence for coherence-based generalization\n\n")
        
        f.write("Classification Condition:\n")
        f.write(f"  Mean difference (X - Y): {diff_cond2.mean():.4f}\n")
        f.write(f"  SD: {diff_cond2.std():.4f}\n")
        f.write(f"  One-sample t-test: t({len(diff_cond2)-1}) = {t_stat_c2:.3f}, p = {p_val_c2:.4f} (one-tailed)\n")
        f.write(f"  Cohen's d = {d_c2:.3f}\n")
        f.write(f"  Interpretation: {'Significant' if p_val_c2 < 0.05 else 'Not significant'} evidence for coherence-based generalization\n\n")
        
        f.write("=" * 80 + "\n")
        f.write("INDEPENDENT SAMPLES T-TEST: Comparing Conditions\n")
        f.write("=" * 80 + "\n\n")
        f.write("H0: mean_diff_cond1 = mean_diff_cond2 (no learning mode effect)\n")
        f.write("H1: mean_diff_cond1 ≠ mean_diff_cond2 (learning mode affects coherence)\n\n")
        
        f.write("Difference Scores (Generative Study vs Classification):\n")
        f.write(f"  Generative Study mean: {diff_cond1.mean():.4f}\n")
        f.write(f"  Classification mean: {diff_cond2.mean():.4f}\n")
        f.write(f"  Independent t-test: t({len(diff_cond1) + len(diff_cond2) - 2}) = {t_between:.3f}, p = {p_between:.4f}\n")
        f.write(f"  Cohen's d = {d_between:.3f}\n")
        f.write(f"  Interpretation: {'Significant' if p_between < 0.05 else 'Not significant'} difference between conditions\n\n")
        
        f.write("=" * 80 + "\n")
        f.write("SUMMARY\n")
        f.write("=" * 80 + "\n\n")
        f.write("The difference score (X - Y) directly tests coherence-based generalization:\n")
        f.write("  - Positive scores indicate X items (on Alpha diagonal) receive more Alpha\n")
        f.write("    responses than Y items (parallel diagonal), consistent with DIVA's\n")
        f.write("    coherence-based prediction.\n")
        f.write("  - Scores near zero indicate no differentiation between X and Y, consistent\n")
        f.write("    with GCM's similarity-based prediction (both equidistant from exemplars).\n\n")
        
        f.write("Results:\n")
        if p_val_c1 < 0.05 or p_val_c2 < 0.05:
            f.write("  Evidence for coherence-based generalization was found in ")
            if p_val_c1 < 0.05 and p_val_c2 < 0.05:
                f.write("both conditions.\n")
            elif p_val_c1 < 0.05:
                f.write("the Generative Study condition only.\n")
            else:
                f.write("the Classification condition only.\n")
        else:
            f.write("  No significant evidence for coherence-based generalization in either condition.\n")
        
        if p_between < 0.05:
            f.write(f"  The conditions differed significantly in their difference scores.\n")
        else:
            f.write(f"  The conditions did not differ significantly in their difference scores.\n")
        
        f.write("\n" + "=" * 80 + "\n")
    
    print(f"\n{'=' * 80}")
    print(f"Results saved to: {output_file}")
    print("=" * 80)


if __name__ == '__main__':
    main()
