"""Explicit, audited cleaning; learned transformations belong in training pipelines."""
import pandas as pd
import numpy as np


def clean_frame(frame, target=None, drop_duplicates=True, normalize_text=False,
                replace_infinite=True, drop_missing_target=False, numeric_columns=()):
    if target is not None and target not in frame:
        raise ValueError('Target column not found')
    if drop_missing_target and target is None:
        raise ValueError('Target required to drop missing labels')
    df = frame.copy(deep=True)
    audit = {'text_changed': {}, 'infinite_replaced': {}, 'numeric_converted': [],
             'duplicates_removed': 0, 'missing_target_removed': 0}
    for c in numeric_columns:
        if c not in df or c == target:
            raise ValueError('Invalid numeric feature: '+str(c))
        converted = pd.to_numeric(df[c], errors='coerce')
        if (converted.isna() & df[c].notna()).any():
            raise ValueError('Invalid numeric values in '+str(c))
        df[c] = converted
        audit['numeric_converted'].append(c)
    for c in df:
        if c == target:
            continue
        if normalize_text and (pd.api.types.is_object_dtype(df[c]) or pd.api.types.is_string_dtype(df[c])):
            before = df[c]
            after = before.map(lambda x: x.strip() if isinstance(x, str) else x)
            after = after.map(lambda x: None if isinstance(x, str) and not x else x)
            audit['text_changed'][str(c)] = sum(isinstance(x,str) and (not x.strip() or x != x.strip()) for x in before)
            df[c] = after
        if replace_infinite and pd.api.types.is_numeric_dtype(df[c]):
            mask = df[c].isin([np.inf, -np.inf])
            audit['infinite_replaced'][str(c)] = int(mask.sum())
            df[c] = df[c].mask(mask)
    if drop_missing_target:
        n = len(df); df = df.dropna(subset=[target]); audit['missing_target_removed'] = n-len(df)
    if drop_duplicates:
        n = len(df); df = df.drop_duplicates(); audit['duplicates_removed'] = n-len(df)
    if df.empty:
        raise ValueError('Cleaning would remove all rows')
    return df, {'rows_before':len(frame), 'rows_after':len(df), 'missing_before':int(frame.isna().sum().sum()), 'missing_after':int(df.isna().sum().sum()), **audit}
