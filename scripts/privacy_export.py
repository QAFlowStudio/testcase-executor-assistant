"""Create a portable, minimally disclosed report projection. Image/privacy review remains human work."""
import hashlib
import json
import re
from pathlib import Path

from record_contracts import private_evidence

SENSITIVE = re.compile(r'password|passwd|secret|token|authorization|cookie|api[_-]?key|signature|session[_-]?id', re.I)
PATH = re.compile(r'(?<![A-Za-z0-9])(?:[A-Za-z]:[\\/][^\s<>"\r\n]+|/(?:' + 'Users|home' + r')/[^\s<>"\r\n]+)')
ASSIGNMENT = re.compile(r'\b(password|passwd|secret|token|authorization|cookie|api[_-]?key|signature)\b[\s"\x27]*[:=]\s*[^\r\n,;}]+', re.I)
BEARER = re.compile(r'\bBearer\s+[A-Za-z0-9._~+/-]+=*', re.I)


def sanitize(value, stats=None):
    stats = stats if stats is not None else {'redacted_fields': 0, 'redacted_texts': 0}
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if SENSITIVE.search(key):
                result[key] = '[REDACTED]'
                stats['redacted_fields'] += 1
            else:
                result[key] = sanitize(item, stats)
        return result
    if isinstance(value, list):
        return [sanitize(v, stats) for v in value]
    if isinstance(value, str):
        safe = PATH.sub('[LOCAL_PATH]', value)
        safe = ASSIGNMENT.sub(lambda m: m.group(1) + '=[REDACTED]', safe)
        safe = BEARER.sub('Bearer [REDACTED]', safe)
        safe = re.sub(r'(https?://)[^\s/@:]+:[^\s/@]+@', r'\1[REDACTED]@', safe)
        if safe != value:
            stats['redacted_texts'] += 1
        return safe
    return value


def project_report(private_data, output):
    """Only referenced evidence is copied. Original authentication state is never exported."""
    stats = {'redacted_fields': 0, 'redacted_texts': 0, 'excluded_evidence': [],
             'manual_review': 'pending; inspect images, personal information and business-sensitive text before sharing'}
    paths = sorted({p for c in private_data['cases'] for row in [*c['steps'], *c['history']] for p in row.get('evidence', [])})
    mapping = {}
    for number, filename in enumerate(paths, 1):
        original = Path(filename)
        if private_evidence(original):
            stats['excluded_evidence'].append('authentication/private evidence')
            continue
        extension = original.suffix.lower()
        relative = f'evidence/{number:03d}{extension if extension in (".txt", ".md", ".json", ".png", ".jpg", ".jpeg") else ".bin"}'
        target = output / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if extension in ('.txt', '.md', '.json'):
            text = original.read_text(encoding='utf-8-sig', errors='replace')
            try:
                structured = json.loads(text)
            except json.JSONDecodeError:
                structured = None
            # Browser storage state is not a suitable assertion artifact, even under an innocent filename.
            if isinstance(structured, dict) and 'cookies' in structured and 'origins' in structured:
                stats['excluded_evidence'].append('browser storage state')
                continue
            text = (json.dumps(sanitize(structured, stats), ensure_ascii=False, indent=2)
                    if structured is not None else sanitize(text, stats))
            target.write_text(text, encoding='utf-8')
        elif extension in ('.png', '.jpg', '.jpeg'):
            target.write_bytes(original.read_bytes())
        else:
            stats['excluded_evidence'].append('binary/trace artifact requires a separate reviewed export')
            continue
        mapping[filename] = relative

    def project(value, key=''):
        if isinstance(value, str):
            if value in mapping:
                return mapping[value]
            if key == 'path' and Path(value).is_absolute():
                return 'source-input' + Path(value).suffix.lower()
            return value
        if isinstance(value, list):
            if key == 'evidence':
                return [mapping[p] for p in value if p in mapping]
            return [project(v) for v in value]
        if isinstance(value, dict):
            result = {}
            for k, item in value.items():
                if k == 'evidence_metadata':
                    # Preserve original digest provenance separately from the sanitized derivative digest.
                    result[k] = [{'path': mapping[m['path']], 'original_sha256': m.get('sha256'),
                                  'export_sha256': hashlib.sha256((output / mapping[m['path']]).read_bytes()).hexdigest(),
                                  'size': (output / mapping[m['path']]).stat().st_size}
                                 for m in item if m.get('path') in mapping]
                else:
                    result[k] = project(item, k)
            return result
        return value

    safe = sanitize(project(private_data), stats)
    safe['export_check'] = {**stats, 'automatic_checks': 'common secret fields/text and personal paths projected; auth files excluded',
                            'privacy_guarantee': False}
    return safe
