"""Present canonical execution records as local HTML; never runs business tests."""
import base64
import html
import json
from pathlib import Path


def h(value):
    return html.escape(str(value), quote=True)


def table(headers, rows):
    return ('<div class="table-wrap"><table><thead><tr>'
            + ''.join('<th>' + h(v) + '</th>' for v in headers) + '</tr></thead><tbody>'
            + ''.join('<tr>' + ''.join('<td>' + h(v) + '</td>' for v in row) + '</tr>' for row in rows)
            + '</tbody></table></div>')


def evidence_html(filename):
    path = Path(filename).resolve()
    link = '<a href="' + h(path.as_uri()) + '">' + h(path.name) + '</a>'
    if not path.is_file():
        return '<p>证据不可用：' + h(path.name) + '</p>'
    if path.suffix.lower() in ('.png', '.jpg', '.jpeg') and path.stat().st_size <= 5 * 1024 * 1024:
        raw = path.read_bytes()
        mime = 'image/png' if raw.startswith(b'\x89PNG\r\n\x1a\n') else 'image/jpeg' if raw.startswith(b'\xff\xd8\xff') else None
        if mime:
            return ('<details class="evidence"><summary>' + h(path.name)
                    + '</summary><img loading="lazy" alt="' + h(path.name) + '" src="data:'
                    + mime + ';base64,' + base64.b64encode(raw).decode('ascii') + '"></details>')
    if path.suffix.lower() in ('.txt', '.json', '.md'):
        with path.open(encoding='utf-8-sig', errors='replace') as stream:
            content = stream.read(20001)
        note = '\n（预览截取前20000字符，完整内容见证据文件。）' if len(content) > 20000 else ''
        return '<details class="evidence"><summary>' + h(path.name) + '</summary><pre>' + h(content[:20000] + note) + '</pre>' + link + '</details>'
    return '<p>' + link + '（单独文件；交付时核对可访问性）</p>'


def render_html(data):
    """All counts and states come from the validated canonical JSON, not a second result algorithm."""
    stats, cases = data['summary'], data['cases']
    state_rows = [(name, sum(stats[key].values()), *(stats[key][s] for s in ('PASS', 'FAIL', 'BLOCK', 'NOT RUN')))
                  for name, key in (('用例', 'cases'), ('步骤', 'steps'))]
    sections = ['<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
                '<meta name="viewport" content="width=device-width, initial-scale=1">',
                '<title>测试用例执行报告</title><style>' + STYLE + '</style></head><body><main>',
                '<header><p class="eyebrow">UI + API · 真实观察汇总</p><h1>测试用例执行报告</h1>',
                '<p>运行：' + h(data['run_id']) + ' · 目标：' + h(data['base_url']) + '</p></header>',
                '<section><h2>执行概况</h2>',
                table(('层级', '纳入总量', 'PASS', 'FAIL', 'BLOCK', 'NOT RUN'), state_rows),
                '<p>用例通过率：<b>' + h(stats['pass_rate']) + '</b> · 判定完成比例：<b>' + h(stats['completion_rate']) + '</b></p>',
                '<p>当前失败组：' + h(stats.get('failure_groups', 0)) + ' · 差异观察组：' + h(stats.get('observation_groups', 0))
                + ' · 建议移交步骤：' + h(stats.get('referred_steps', 0)) + '</p>',
                '<p class="note">通过率 = PASS / (PASS + FAIL)；判定完成比例 = (PASS + FAIL) / 全部纳入用例。'
                '未测、阻塞、移交仍在总量中；没有 FAIL 不等于充分执行或具备发布条件。统计依据已记录的最新 attempt，报告生成不重放业务。</p>',
                '<p>实际已判定步骤层级：' + h(json.dumps(stats.get('executed_methods', {}), ensure_ascii=False)) + '</p>']
    if data.get('excluded_case_ids'):
        sections.append('<p>未纳入本轮：' + h(', '.join(data['excluded_case_ids'])) + '</p>')
    if data.get('workbook_delivery') == 'pending':
        sections.append('<p class="pending">Excel 执行副本尚待生成：当前仅提供回填计划。</p>')
    sections += ['</section><section><h2>失败与待判断事项</h2>']
    issues = []
    for case in cases:
        for step in case['steps']:
            if step['status'] in ('FAIL', 'BLOCK', 'NOT RUN') or step.get('observation'):
                assessment = step.get('assessment', {})
                observation = step.get('observation', {})
                issues.append((case['id'] + ' ' + case['title'], step['number'], step['status'],
                               step.get('defect_id', observation.get('id', '—')),
                               observation.get('description', ''), step['actual'], step.get('reason', ''),
                               assessment.get('recommended_owner', ''), assessment.get('next_action', '')))
    sections.append(table(('原用例', '步骤', '状态', '分组/观察', '差异/口径', '实际/现象', '原因', '建议负责人', '下一步'), issues)
                    if issues else '<p>未记录当前失败或未判定步骤；需求覆盖和剩余业务风险仍需结合来源审核。</p>')
    sections += ['</section><section><h2>全部原用例</h2><div class="filters">',
                 '<label>搜索 <input id="search" type="search" placeholder="用例编号或标题"></label>',
                 '<label>状态 <select id="status"><option value="">全部</option>'
                 + ''.join('<option>' + s + '</option>' for s in ('PASS', 'FAIL', 'BLOCK', 'NOT RUN')) + '</select></label></div>']
    for case in cases:
        title = case['id'] + ' ' + case['title']
        sections.append('<details class="case" data-status="' + h(case['status']) + '"><summary><span class="badge '
                        + h(case['status'].lower().replace(' ', '-')) + '">' + h(case['status'])
                        + '</span><strong>' + h(title) + '</strong><span class="attempt">attempt ' + h(case['attempt']) + '</span></summary>')
        sections.append('<p>前提：' + h('；'.join(case['preconditions']) or '未声明') + '</p>')
        sections.append(table(('步骤', '动作', '原预期', '状态', '实际层', '实际/原因', '判定依据'),
                              [(s['number'], s['action'], s['expected'], s['status'], s.get('method', 'none'),
                                s['actual'], s.get('comparison_basis', '')) for s in case['steps']]))
        history = case.get('history', [])
        sections.append('<details><summary>观察与复测历史（' + h(len(history)) + '条）</summary>'
                        + table(('attempt', '步骤', '状态', '层', '观察时间', '实际'),
                                [(e['attempt'], e['step'], e['status'], e.get('method', 'web_ui'), e['observed_at'], e['actual']) for e in history]) + '</details>')
        files = sorted({p for entry in [*case['steps'], *history] for p in entry.get('evidence', [])})
        sections += ['<div class="evidence-list">' + ''.join(evidence_html(p) for p in files) + '</div>', '</details>']
    sections += ['</section><section><h2>依据、适配与执行限制</h2>']
    for title, value in (('用例来源与摘要', data.get('source', {})),
                         ('Agent 适配分析与移交建议', data.get('assessment') or '旧版运行未记录适配计划'),
                         ('环境、数据与保留策略', data.get('execution_context', {}))):
        sections.append('<details><summary>' + h(title) + '</summary><pre>'
                        + h(json.dumps(value, ensure_ascii=False, indent=2)) + '</pre></details>')
    sections += ['<p class="note">原预期、证据和适配语义由执行者核实；文件存在性不证明业务断言充分。'
                 '仅执行已有用例不能推导需求全覆盖；质量评估应结合风险、未测范围和证据。报告只向获授权的审核者交付。</p>',
                 '</section></main><script>' + SCRIPT + '</script></body></html>']
    return ''.join(sections)


STYLE = '''
:root{font-family:system-ui,"Microsoft YaHei",sans-serif;color:#17243b;background:#f3f5f8;font-size:14px}
body{margin:0}main{max-width:1240px;margin:36px auto;padding:0 22px}header{margin-bottom:26px}
h1{font-size:30px;margin:8px 0}h2{font-size:19px;margin:0 0 16px}.eyebrow{color:#3763b2;letter-spacing:.05em}
section{background:white;border:1px solid #dde3ed;border-radius:12px;padding:22px;margin:18px 0}
.table-wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;margin:12px 0}td,th{padding:10px 12px;text-align:left;border:1px solid #e0e5ed;vertical-align:top;white-space:pre-wrap;overflow-wrap:anywhere}
th{background:#f3f6fb;font-weight:600}.note{color:#52627b;line-height:1.8}.pending{color:#924900;font-weight:600}
summary{cursor:pointer;padding:10px 0}details{margin:10px 0}.case{border:1px solid #dce3ed;border-radius:8px;padding:4px 14px}
.case>summary{display:flex;align-items:center;gap:12px;flex-wrap:wrap}.badge{border-radius:5px;padding:4px 8px;font-size:12px;font-weight:700}
.pass{background:#e2f4eb;color:#176843}.fail{background:#fce6e6;color:#a82e32}.block{background:#fff0d8;color:#885413}.not-run{background:#e9edf4;color:#4d607b}
.attempt{margin-left:auto;color:#6d7c92}.filters{display:flex;gap:18px;flex-wrap:wrap;margin-bottom:18px}input,select{border:1px solid #bcc8d9;border-radius:5px;padding:8px;font:inherit}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f6fa;padding:14px;border-radius:6px}.evidence img{max-width:100%;height:auto;border:1px solid #dde3ed}a{color:#2459ac}
@media(max-width:650px){main{margin:18px auto;padding:0 12px}section{padding:14px}.attempt{margin-left:0}}
'''

SCRIPT = '''
const search = document.getElementById('search');
const status = document.getElementById('status');
function filterCases() {
  const query = search.value.trim().toLocaleLowerCase();
  for (const item of document.querySelectorAll('.case')) {
    const title = item.querySelector('strong').textContent.toLocaleLowerCase();
    item.hidden = !title.includes(query) || (status.value && item.dataset.status !== status.value);
  }
}
search.addEventListener('input', filterCases);
status.addEventListener('change', filterCases);
'''
