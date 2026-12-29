import argparse
import json
from .config import Config
from .llm import OllamaClient, LLMError

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check-llm', action='store_true')
    parser.add_argument('--tool', choices=['generate_report','save_model','predict_model','list_models','inspect_model','visualize_dataset','explain_model','visualize_forecast','forecast_series','automl_search','explore_clusters','train_regressor','preprocess_dataset','clean_advanced','analyze_dataset','inspect_dataset','clean_dataset','train_classifier','profile_dataset','list_datasets'])
    parser.add_argument('--file')
    parser.add_argument('--task', choices=['classification','regression'], default='classification')
    parser.add_argument('--search-method', choices=['grid','random','bayesian'], default='grid')
    parser.add_argument('--candidate-budget', type=int, default=12)
    parser.add_argument('--boosting', action='store_true')
    parser.add_argument('--expanded', action='store_true')
    parser.add_argument('--folds', type=int, default=3)
    parser.add_argument('--explorer', default='kmeans')
    parser.add_argument('--clusters', type=int, default=3)
    parser.add_argument('--contamination', type=float, default=.1)
    parser.add_argument('--exclude', action='append', default=[])
    parser.add_argument('--regressor', default='linear_regression')
    parser.add_argument('--classifier', default='logistic_regression')
    parser.add_argument('--output')
    parser.add_argument('--target')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--normalize-text', action='store_true')
    parser.add_argument('--drop-missing-target', action='store_true')
    parser.add_argument('--numeric-column', action='append', default=[])
    parser.add_argument('--imputation', choices=['mean','median','most_frequent','knn'], default='median')
    parser.add_argument('--scaling', choices=['none','standard','minmax','robust'], default='standard')
    parser.add_argument('--encoding', choices=['onehot','ordinal'], default='onehot')
    parser.add_argument("--reduction", choices=["none","select","pca"], default="none")
    parser.add_argument("--feature-count", type=int)
    parser.add_argument("--power", action="store_true")
    parser.add_argument("--balance", choices=["none","over","under","smote"], default="none")
    parser.add_argument('--recover', action='store_true')
    parser.add_argument('--allow-recovery', action='append', default=[])
    parser.add_argument('--max-retries', type=int, default=1)
    parser.add_argument('--time-column')
    parser.add_argument('--forecaster', default='naive')
    parser.add_argument('--horizon', type=int, default=5)
    parser.add_argument('--window', type=int, default=3)
    parser.add_argument('--alpha', type=float, default=.3)
    parser.add_argument('--chart')
    parser.add_argument('--column')
    parser.add_argument('--second-column')
    parser.add_argument('--model-id')
    parser.add_argument('--record', type=json.loads)
    parser.add_argument('--report-task', choices=['classification','regression'])
    args = parser.parse_args()
    config = Config.from_env()
    config.initialize()
    result = {'status': 'foundation_ready', 'workspace': str(config.workspace), 'model': config.model, 'llm_connected': False}
    if args.tool:
        from .tools import ToolEngine, ToolError
        arguments = {} if args.tool == 'list_datasets' else {'file_name': args.file}
        if args.tool in ('forecast_series','visualize_forecast'): arguments.update(target=args.target, time_column=args.time_column, model=args.forecaster, horizon=args.horizon, window=args.window, alpha=args.alpha)
        if args.tool == 'automl_search': arguments.update(target=args.target, task=args.task, folds=args.folds, method=args.search_method, budget=args.candidate_budget, expanded=args.expanded, boosting=args.boosting, imputation=args.imputation, reduction=args.reduction, feature_count=args.feature_count, balance=args.balance)
        if args.tool == 'explore_clusters': arguments.update(model=args.explorer, clusters=args.clusters, contamination=args.contamination, exclude=args.exclude)
        if args.tool == 'clean_dataset': arguments['output_name'] = args.output
        if args.tool in ('train_classifier', 'analyze_dataset'): arguments['target'] = args.target
        if args.tool in ('preprocess_dataset','train_classifier','train_regressor'):
            arguments.update(target=args.target, imputation=args.imputation, scaling=args.scaling, encoding=args.encoding, reduction=args.reduction, feature_count=args.feature_count, power=args.power, balance=args.balance)
        if args.tool == 'train_classifier': arguments['model'] = args.classifier
        if args.tool == 'train_regressor': arguments['model'] = args.regressor
        if args.tool == 'clean_advanced':
            arguments.update(output_name=args.output, target=args.target, dry_run=args.dry_run, normalize_text=args.normalize_text, drop_missing_target=args.drop_missing_target, numeric_columns=args.numeric_column)
        if args.tool in ('visualize_dataset','explain_model','visualize_forecast'): arguments['output_name'] = args.output
        if args.tool == 'visualize_dataset': arguments.update(chart=args.chart or 'histogram',column=args.column,second_column=args.second_column)
        if args.tool == 'explain_model': arguments.update(target=args.target,task=args.task,chart=args.chart or 'importance')
        if args.tool == 'save_model': arguments.update(target=args.target,model_id=args.model_id,task=args.task)
        if args.tool == 'predict_model': arguments.update(model_id=args.model_id,record=args.record)
        if args.tool == 'generate_report': arguments.update(output_name=args.output,target=args.target,task=args.report_task)
        if args.tool == 'list_models': arguments = {}
        if args.tool == 'inspect_model': arguments = {'model_id':args.model_id}
        try:
            if args.recover:
                from .recovery import recover
                outcome = recover(ToolEngine(config), args.tool, arguments, args.allow_recovery, args.max_retries)
                print(json.dumps(outcome, indent=2))
                return 0 if outcome['verified'] else 1
            print(json.dumps(ToolEngine(config).execute(args.tool, arguments), indent=2))
            return 0
        except ToolError as exc:
            print(json.dumps(exc.to_dict(), indent=2))
            return 1
        except ValueError as exc:
            print(json.dumps({'status':'invalid_recovery_request','error':str(exc)}, indent=2))
            return 1
    if args.check_llm:
        try:
            result.update(status='llm_ready', answer=OllamaClient(config).smoke_test()['answer'], llm_connected=True)
        except LLMError as exc:
            result.update(status='llm_check_failed', error=str(exc))
            print(json.dumps(result, indent=2))
            return 1
    print(json.dumps(result, indent=2))
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
