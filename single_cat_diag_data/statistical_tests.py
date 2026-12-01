import pandas as pd
import numpy as np
from scipy import stats
import os
from datetime import datetime

# Create output directory
os.makedirs('single_cat_diag_data/writeup_textfiles', exist_ok=True)

# Open output file for writing
output_file = 'single_cat_diag_data/writeup_textfiles/statistical_results.txt'
output_lines = []

def print_and_save(text=""):
    """Print to console and save to output list"""
    print(text)
    output_lines.append(text)

print_and_save("="*70)
print_and_save("STATISTICAL TESTS: X vs Y Items")
print_and_save(f"Analysis Date: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
print_and_save("="*70)

# ==========================================
# LOAD LEARNER SUBJECT IDS
# ==========================================
learners_cond1 = pd.read_csv('single_cat_diag_data/condition_1_learners.csv')['subject_id'].tolist()
learners_cond2 = pd.read_csv('single_cat_diag_data/condition_2_learners.csv')['subject_id'].tolist()

print_and_save(f"\nSample Sizes (≥70% accuracy on trained items at test):")
print_and_save(f"  Generative Study Condition: n = {len(learners_cond1)}")
print_and_save(f"  Classification Condition: n = {len(learners_cond2)}")

# ==========================================
# TEST PHASE ANALYSIS
# ==========================================
print_and_save("\n" + "="*70)
print_and_save("TEST PHASE: GENERALIZATION TO X vs Y ITEMS")
print_and_save("="*70)

# Load and filter test data
df_test_cond1 = pd.read_csv('single_cat_diag_data/condition_1_testPhase.csv')
df_test_cond2 = pd.read_csv('single_cat_diag_data/condition_2_testPhase.csv')

df_test_cond1 = df_test_cond1[df_test_cond1['subject_id'].isin(learners_cond1)]
df_test_cond2 = df_test_cond2[df_test_cond2['subject_id'].isin(learners_cond2)]

# Code responses as 1 if "Alpha", 0 otherwise
df_test_cond1['chose_A'] = df_test_cond1['response'].astype(str).str.lower().isin(['a', 'alpha']).astype(float)
df_test_cond2['chose_A'] = df_test_cond2['response'].astype(str).str.lower().isin(['a', 'alpha']).astype(float)

# Calculate mean response per subject for X and Y items
def get_subject_means(df):
    x_items = df[df['category'] == 'x'].groupby('subject_id')['chose_A'].mean()
    y_items = df[df['category'] == 'y'].groupby('subject_id')['chose_A'].mean()
    return x_items, y_items

x_cond1, y_cond1 = get_subject_means(df_test_cond1)
x_cond2, y_cond2 = get_subject_means(df_test_cond2)

# WITHIN-CONDITION TESTS (Paired t-tests, one-tailed)
print_and_save("\n--- WITHIN-CONDITION COMPARISONS (Paired t-tests) ---")
print_and_save("H0: P(Alpha|X) = P(Alpha|Y)")
print_and_save("H1: P(Alpha|X) > P(Alpha|Y) (coherence-based generalization)")

# Condition 1: X vs Y (one-tailed)
t_stat_c1, p_val_c1_two = stats.ttest_rel(x_cond1, y_cond1)
p_val_c1 = p_val_c1_two / 2 if t_stat_c1 > 0 else 1 - p_val_c1_two / 2
print_and_save(f"\nGenerative Study Condition:")
print_and_save(f"  Mean X items: {x_cond1.mean():.3f} (SD = {x_cond1.std():.3f})")
print_and_save(f"  Mean Y items: {y_cond1.mean():.3f} (SD = {y_cond1.std():.3f})")
print_and_save(f"  Paired t-test: t({len(x_cond1)-1}) = {t_stat_c1:.3f}, p = {p_val_c1:.4f} (one-tailed)")
print_and_save(f"  Cohen's d = {(x_cond1.mean() - y_cond1.mean()) / x_cond1.std():.3f}")

# Condition 2: X vs Y (one-tailed)
t_stat_c2, p_val_c2_two = stats.ttest_rel(x_cond2, y_cond2)
p_val_c2 = p_val_c2_two / 2 if t_stat_c2 > 0 else 1 - p_val_c2_two / 2
print_and_save(f"\nClassification Condition:")
print_and_save(f"  Mean X items: {x_cond2.mean():.3f} (SD = {x_cond2.std():.3f})")
print_and_save(f"  Mean Y items: {y_cond2.mean():.3f} (SD = {y_cond2.std():.3f})")
print_and_save(f"  Paired t-test: t({len(x_cond2)-1}) = {t_stat_c2:.3f}, p = {p_val_c2:.4f} (one-tailed)")
print_and_save(f"  Cohen's d = {(x_cond2.mean() - y_cond2.mean()) / x_cond2.std():.3f}")

# BETWEEN-CONDITION TEST (Independent t-test on difference scores)
print_and_save("\n--- BETWEEN-CONDITION COMPARISON (Difference Scores) ---")

# Calculate difference scores per subject
diff_cond1 = x_cond1 - y_cond1
diff_cond2 = x_cond2 - y_cond2

t_stat_diff, p_val_diff = stats.ttest_ind(diff_cond1, diff_cond2)
pooled_std_diff = np.sqrt(((len(diff_cond1)-1)*diff_cond1.std()**2 + (len(diff_cond2)-1)*diff_cond2.std()**2) / (len(diff_cond1)+len(diff_cond2)-2))
cohens_d_diff = (diff_cond1.mean() - diff_cond2.mean()) / pooled_std_diff

print_and_save(f"\nDifference Scores (X - Y):")
print_and_save(f"  Generative Study mean: {diff_cond1.mean():.3f} (SD = {diff_cond1.std():.3f})")
print_and_save(f"  Classification mean: {diff_cond2.mean():.3f} (SD = {diff_cond2.std():.3f})")
print_and_save(f"  Independent t-test: t({len(diff_cond1)+len(diff_cond2)-2}) = {t_stat_diff:.3f}, p = {p_val_diff:.4f}")
print_and_save(f"  Cohen's d = {cohens_d_diff:.3f}")

# ==========================================
# TYPICALITY PHASE ANALYSIS
# ==========================================
print_and_save("\n" + "="*70)
print_and_save("TYPICALITY PHASE: RATINGS OF X vs Y ITEMS")
print_and_save("="*70)

# Load and filter typicality data
df_typ_cond1 = pd.read_csv('single_cat_diag_data/condition_1_typicality.csv')
df_typ_cond2 = pd.read_csv('single_cat_diag_data/condition_2_typicality.csv')

df_typ_cond1 = df_typ_cond1[df_typ_cond1['subject_id'].isin(learners_cond1)]
df_typ_cond2 = df_typ_cond2[df_typ_cond2['subject_id'].isin(learners_cond2)]

# Ensure responses are numeric
df_typ_cond1['response'] = pd.to_numeric(df_typ_cond1['response'], errors='coerce')
df_typ_cond2['response'] = pd.to_numeric(df_typ_cond2['response'], errors='coerce')

# Identify X and Y items based on stimId (not category column)
def get_subject_typ_means(df):
    # X items are those with stimId starting with 'X'
    x_items = df[df['stimId'].str.startswith('X')].groupby('subject_id')['response'].mean()
    # Y items are those with stimId starting with 'Y'
    y_items = df[df['stimId'].str.startswith('Y')].groupby('subject_id')['response'].mean()
    return x_items, y_items

x_typ_c1, y_typ_c1 = get_subject_typ_means(df_typ_cond1)
x_typ_c2, y_typ_c2 = get_subject_typ_means(df_typ_cond2)

# WITHIN-CONDITION TESTS (Paired t-tests)
print_and_save("\n--- WITHIN-CONDITION COMPARISONS (Paired t-tests) ---")

# Condition 1: X vs Y
t_stat_typ_c1, p_val_typ_c1 = stats.ttest_rel(x_typ_c1, y_typ_c1)
print_and_save(f"\nGenerative Study Condition:")
print_and_save(f"  Mean X items: {x_typ_c1.mean():.3f} (SD = {x_typ_c1.std():.3f})")
print_and_save(f"  Mean Y items: {y_typ_c1.mean():.3f} (SD = {y_typ_c1.std():.3f})")
print_and_save(f"  Paired t-test: t({len(x_typ_c1)-1}) = {t_stat_typ_c1:.3f}, p = {p_val_typ_c1:.4f}")
print_and_save(f"  Cohen's d = {(x_typ_c1.mean() - y_typ_c1.mean()) / x_typ_c1.std():.3f}")

# Condition 2: X vs Y
t_stat_typ_c2, p_val_typ_c2 = stats.ttest_rel(x_typ_c2, y_typ_c2)
print_and_save(f"\nClassification Condition:")
print_and_save(f"  Mean X items: {x_typ_c2.mean():.3f} (SD = {x_typ_c2.std():.3f})")
print_and_save(f"  Mean Y items: {y_typ_c2.mean():.3f} (SD = {y_typ_c2.std():.3f})")
print_and_save(f"  Paired t-test: t({len(x_typ_c2)-1}) = {t_stat_typ_c2:.3f}, p = {p_val_typ_c2:.4f}")
print_and_save(f"  Cohen's d = {(x_typ_c2.mean() - y_typ_c2.mean()) / x_typ_c2.std():.3f}")

# BETWEEN-CONDITION TEST (Independent t-test on difference scores)
print_and_save("\n--- BETWEEN-CONDITION COMPARISON (Difference Scores) ---")

# Calculate difference scores per subject
diff_typ_c1 = x_typ_c1 - y_typ_c1
diff_typ_c2 = x_typ_c2 - y_typ_c2

t_stat_typ_diff, p_val_typ_diff = stats.ttest_ind(diff_typ_c1, diff_typ_c2)
pooled_std_typ_diff = np.sqrt(((len(diff_typ_c1)-1)*diff_typ_c1.std()**2 + (len(diff_typ_c2)-1)*diff_typ_c2.std()**2) / (len(diff_typ_c1)+len(diff_typ_c2)-2))
cohens_d_typ_diff = (diff_typ_c1.mean() - diff_typ_c2.mean()) / pooled_std_typ_diff

print_and_save(f"\nDifference Scores (X - Y):")
print_and_save(f"  Generative Study mean: {diff_typ_c1.mean():.3f} (SD = {diff_typ_c1.std():.3f})")
print_and_save(f"  Classification mean: {diff_typ_c2.mean():.3f} (SD = {diff_typ_c2.std():.3f})")
print_and_save(f"  Independent t-test: t({len(diff_typ_c1)+len(diff_typ_c2)-2}) = {t_stat_typ_diff:.3f}, p = {p_val_typ_diff:.4f}")
print_and_save(f"  Cohen's d = {cohens_d_typ_diff:.3f}")

print_and_save("\n" + "="*70)
print_and_save("ANALYSIS COMPLETE")
print_and_save("="*70)

# Save all output to file
with open(output_file, 'w') as f:
    f.write('\n'.join(output_lines))

print(f"\nStatistical results saved to: {output_file}")
