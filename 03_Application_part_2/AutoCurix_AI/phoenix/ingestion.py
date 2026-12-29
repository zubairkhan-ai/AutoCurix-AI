"""Bounded local tabular ingestion; never modifies source files."""
from pathlib import Path
import csv
import io
import json
import zipfile
import pandas as pd

FORMATS = {'.csv', '.tsv', '.xlsx', '.json', '.parquet'}

class IngestionError(ValueError):
    pass

class DatasetStore:
    def __init__(self, config):
        self.root = (config.workspace / 'datasets').resolve()
        self.limit = config.dataset_max_bytes

    def path(self, name):
        if not isinstance(name, str) or not name or '/' in name or '\\' in name or ':' in name:
            raise IngestionError('Expected a dataset filename, not a path')
        p = (self.root / name).resolve()
        if p.parent != self.root or p.suffix.lower() not in FORMATS:
            raise IngestionError('Unsupported or unauthorized dataset')
        if not p.is_file():
            raise IngestionError('Dataset not found')
        if p.stat().st_size > self.limit:
            raise IngestionError('Dataset exceeds configured byte limit')
        return p

    def load(self, name):
        p = self.path(name)
        ext = p.suffix.lower()
        encoding = delimiter = None
        try:
            if ext in {'.csv', '.tsv'}:
                raw = p.read_bytes()
                try:
                    text = raw.decode('utf-8-sig'); encoding = 'utf-8-sig'
                except UnicodeDecodeError:
                    text = raw.decode('cp1252'); encoding = 'cp1252'
                if '\x00' in text: raise IngestionError('Binary data in text file')
                if ext == '.tsv': delimiter = '\t'
                else:
                    try: delimiter = csv.Sniffer().sniff(text[:8192], delimiters=',;\t|').delimiter
                    except csv.Error: delimiter = ','
                reader = csv.reader(io.StringIO(text), delimiter=delimiter, strict=True)
                header = next(reader, [])
                if not header or len(set(header)) != len(header) or any(not x.strip() for x in header):
                    raise IngestionError('Invalid or duplicate column names')
                for row in reader:
                    if row and len(row) != len(header): raise IngestionError('Inconsistent row width')
                df = pd.read_csv(io.StringIO(text), sep=delimiter)
            elif ext == '.json':
                records = json.loads(p.read_text(encoding='utf-8-sig'))
                if not isinstance(records, list) or not all(isinstance(r, dict) for r in records):
                    raise IngestionError('JSON must contain an array of flat records')
                if any(isinstance(v, (dict,list)) for r in records for v in r.values()):
                    raise IngestionError('Nested JSON is unsupported')
                df = pd.DataFrame(records)
            elif ext == '.xlsx':
                with zipfile.ZipFile(p) as z:
                    if sum(i.file_size for i in z.infolist()) > self.limit * 5:
                        raise IngestionError('Expanded workbook exceeds safety limit')
                df = pd.read_excel(p, engine='openpyxl', sheet_name=0)
            else:
                import pyarrow.parquet as pq
                pf = pq.ParquetFile(p)
                if sum(pf.metadata.row_group(i).total_byte_size for i in range(pf.metadata.num_row_groups)) > self.limit * 5:
                    raise IngestionError('Expanded parquet exceeds safety limit')
                df = pf.read().to_pandas()
            if df.empty: raise IngestionError('Dataset is empty')
            if not df.columns.is_unique: raise IngestionError('Duplicate columns')
            if any(isinstance(v,(list,dict)) for c in df.select_dtypes(include='object') for v in df[c]):
                raise IngestionError('Nested values unsupported')
        except IngestionError: raise
        except ImportError as exc: raise IngestionError('Install format dependencies from requirements.txt') from exc
        except Exception as exc: raise IngestionError(f'Cannot read {ext} dataset: {exc}') from exc
        return df, {'file':name,'format':ext[1:],'size_bytes':p.stat().st_size,'encoding':encoding,'delimiter':delimiter}

    def profile(self, file_name):
        df, meta = self.load(file_name)
        return {**meta,'rows':len(df),'columns':[str(c) for c in df.columns], 'data_types':{str(c):str(t) for c,t in df.dtypes.items()},'missing_values':{str(c):int(n) for c,n in df.isna().sum().items()}}

    def list_datasets(self):
        return {'datasets':[{'file':p.name,'size_bytes':p.stat().st_size} for p in sorted(self.root.iterdir()) if p.is_file() and not p.is_symlink() and p.suffix.lower() in FORMATS]}
