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


def evidence_html(filename, root=None):
    raw_path = Path(filename)
    path = ((root / raw_path) if root is not None and not raw_path.is_absolute() else raw_path).resolve()
    link = '<a href="' + h(raw_path.as_posix() if not raw_path.is_absolute() else path.as_uri()) + '">' + h(path.name) + '</a>'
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


def render_html(data, evidence_root=None):
    """All counts and states come from the validated canonical JSON, not a second result algorithm."""
    stats, cases = data['summary'], data['cases']
    state_rows = [(name, sum(stats[key].values()), *(stats[key][s] for s in ('PASS', 'FAIL', 'BLOCK', 'NOT RUN')))
                  for name, key in (('用例', 'cases'), ('步骤', 'steps'))]
    sections = ['<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
                '<meta name="viewport" content="width=device-width, initial-scale=1">',
                '<title>测试用例执行报告</title><style>' + STYLE + '</style></head><body><main>',
                '<header><p class="eyebrow">UI + API · 真实观察汇总</p><h1>测试用例执行报告</h1>',
                '<p>运行：' + h(data['run_id']) + ' · 目标：' + h(data['base_url']) + '</p></header>',
                '<section><h2>执行收尾与质量判断</h2>', review_html(data), '</section>',
                '<section><h2>执行概况</h2>',
                table(('层级', '纳入总量', 'PASS', 'FAIL', 'BLOCK', 'NOT RUN'), state_rows),
                '<p>用例通过率：<b>' + h(stats['pass_rate']) + '</b> · 用例已有结论比例：<b>' + h(stats['completion_rate'])
                + '</b> · 步骤已判定比例：<b>' + h(stats.get('step_judgment_rate', '旧记录未统计')) + '</b></p>',
                '<p>当前失败组：' + h(stats.get('failure_groups', 0)) + ' · 差异观察组：' + h(stats.get('observation_groups', 0))
                + ' · 建议移交步骤：' + h(stats.get('referred_steps', 0)) + '</p>',
                '<p class="note">通过率 = PASS / (PASS + FAIL)；用例已有结论比例 = (PASS + FAIL) / 全部纳入用例；步骤比例使用全部纳入步骤为分母。'
                '未测、阻塞、移交仍在总量中；没有 FAIL 不等于充分执行或具备发布条件。统计依据已记录的最新 attempt，报告生成不重放业务。</p>',
                '<p>实际已判定步骤层级：' + h(json.dumps(stats.get('executed_methods', {}), ensure_ascii=False)) + '</p>']
    if stats.get('execution_states'):
        sections.append('<h3>执行过程状态（独立于业务结论）</h3>'
                        + table(('执行过程状态', '步骤数'), sorted(stats['execution_states'].items())))
    lifecycle = data.get('execution_lifecycle')
    if lifecycle:
        sections.append('<details><summary>执行生命周期台账与恢复对账</summary>'
                        + table(('用例', '步骤', 'attempt', '执行过程状态', '计划摘要'),
                                [(item['case_id'], item['step'], item['attempt'], item['state'], item.get('plan_digest', ''))
                                 for item in lifecycle.get('states', [])])
                        + '<pre>' + h(json.dumps(lifecycle.get('reconciliation', {}), ensure_ascii=False, indent=2))
                        + '</pre></details>')
    if data.get('excluded_case_ids'):
        sections.append('<p>未纳入本轮：' + h(', '.join(data['excluded_case_ids'])) + '</p>')
    if data.get('workbook_delivery') == 'pending':
        sections.append('<p class="pending">Excel 执行副本尚待生成：当前仅提供回填计划。</p>')
    if stats.get('legacy_unbound_observations'):
        sections.append('<p class="pending">旧版未绑定证据摘要的观察：' + h(stats['legacy_unbound_observations']) + '条；不虚构历史摘要。</p>')
    for field, title in (('module', '按模块'), ('priority', '按原优先级')):
        groups = sorted({c.get(field) or '未提供' for c in cases})
        sections.append('<details><summary>' + title + '查看失败与未测</summary>'
                        + table(('分组', '总量', 'FAIL', 'BLOCK', 'NOT RUN'),
                                [(group, sum((c.get(field) or '未提供') == group for c in cases),
                                  *(sum((c.get(field) or '未提供') == group and c['status'] == status for c in cases)
                                    for status in ('FAIL', 'BLOCK', 'NOT RUN'))) for group in groups]) + '</details>')
    sections += ['</section><section><h2>失败与待判断事项</h2>']
    issues = []
    for case in cases:
        for step in case['steps']:
            if step['status'] in ('FAIL', 'BLOCK', 'NOT RUN') or step.get('observation'):
                assessment = step.get('assessment', {})
                observation = step.get('observation', {})
                open_item = next((i for i in (data.get('quality_review') or {}).get('open_items', [])
                                  if {'case_id': case['id'], 'step': step['number']} in i['refs']), {})
                issues.append((case['id'] + ' ' + case['title'], step['number'], step['status'],
                               step.get('defect_id', observation.get('id', '—')),
                               observation.get('description', ''), step['actual'], open_item.get('description', step.get('reason', '')),
                               open_item.get('owner', assessment.get('recommended_owner', '')),
                               open_item.get('next_action', assessment.get('next_action', ''))))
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
        sections.append(table(('步骤', '动作', '原预期', '业务结论', '执行过程状态', '实际层', '实际/原因', '判定依据'),
                              [(s['number'], s['action'], s['expected'], s['status'], s.get('execution_state', '—'),
                                s.get('method', 'none'), s['actual'], s.get('comparison_basis', '')) for s in case['steps']]))
        for step in case['steps']:
            if step.get('unobserved_required_layers'):
                sections.append('<p class="pending">步骤' + h(step['number']) + '因已观察失败形成结论；尚未观察的必要层：'
                                + h(', '.join(step['unobserved_required_layers'])) + '。不代表组合验证完整执行。</p>')
        check_rows = []
        for step in case['steps']:
            expected = {c['id']: c for c in step.get('assessment', {}).get('checks', []) if c['step'] == step['number']}
            for check in step.get('checks', []):
                observations = check.get('observations', [])
                check_rows.append((step['number'], check['id'], expected.get(check['id'], {}).get('expected_ref', ''),
                                   check['status'], check['actual'],
                                   '\n'.join(o['layer'] + ': ' + o['actual'] + '；证据：' + ', '.join(o['evidence']) for o in observations)))
        if check_rows:
            sections.append(table(('步骤', '检查', '原预期引用', '状态', '实际', '分层观察与证据'), check_rows))
        history = case.get('history', [])
        sections.append('<details><summary>观察与复测历史（' + h(len(history)) + '条）</summary>'
                        + table(('attempt', '步骤', '状态', '层', '观察时间', '实际'),
                                [(e['attempt'], e['step'], e['status'], e.get('method', 'web_ui'), e['observed_at'], e['actual']) for e in history]) + '</details>')
        files = sorted({p for entry in [*case['steps'], *history] for p in entry.get('evidence', [])})
        sections += ['<div class="evidence-list">' + ''.join(evidence_html(p, evidence_root) for p in files) + '</div>', '</details>']
    sections += ['</section><section><h2>依据、适配与执行限制</h2>']
    for title, value in (('用例来源与摘要', data.get('source', {})),
                         ('Agent 适配分析与移交建议', data.get('assessment') or '旧版运行未记录适配计划'),
                         ('环境、数据与保留策略', data.get('execution_context', {}))):
        sections.append('<details><summary>' + h(title) + '</summary><pre>'
                        + h(json.dumps(value, ensure_ascii=False, indent=2)) + '</pre></details>')
    sections.append('<details><summary>导出隐私检查与人工复核范围</summary><pre>'
                    + h(json.dumps(data.get('export_check', {}), ensure_ascii=False, indent=2)) + '</pre></details>')
    sections += ['<p class="note">原预期、证据和适配语义由执行者核实；文件存在性不证明业务断言充分。'
                 '仅执行已有用例不能推导需求全覆盖；质量评估应结合风险、未测范围和证据。报告只向获授权的审核者交付。</p>',
                 '</section></main><script>' + SCRIPT + '</script></body></html>']
    return ''.join(sections)


def review_html(data):
    state = data.get('closure', {})
    labels = {'running': '执行进行中（阶段报告）', 'incomplete': '执行尚未收尾', 'stopped': '已停止',
              'finished': '已收尾：全部步骤已有判定', 'finished_with_gaps': '已带缺口收尾：仍有未测/阻塞'}
    body = '<p class="pending">' + h(labels.get(state.get('state'), '旧记录未声明收尾状态')) + '</p>'
    if state.get('unexplained_steps'):
        body += '<p>尚缺具体归因的步骤：' + h(json.dumps(state['unexplained_steps'], ensure_ascii=False)) + '</p>'
    review = data.get('quality_review')
    if not review:
        return body + '<p>质量判断尚未补充；统计与记录不能替代剩余风险评估。</p>'
    body += '<p><b>' + h(review['summary']) + '</b></p>'
    for field, title in (('findings', '主要发现'), ('remaining_risks', '剩余风险'), ('evidence_limits', '证据限制'),
                         ('manual_checks', '建议人工核对'), ('retest_scope', '建议复测'), ('open_items', '未测归因与后续动作')):
        rows = [(i['description'], '; '.join(r['case_id'] + '/' + str(r['step']) for r in i['refs']),
                 i.get('owner', ''), i.get('next_action', ''),
                 json.dumps(i['blocked_by'], ensure_ascii=False) if i.get('blocked_by') else '') for i in review.get(field, [])]
        if rows:
            body += '<h3>' + title + '</h3>' + table(('说明', '关联原用例/步骤', '负责人', '下一步', '依赖前步'), rows)
    return body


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
