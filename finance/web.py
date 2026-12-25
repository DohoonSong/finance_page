from flask import Blueprint, abort, current_app, redirect, render_template, url_for
from .auth import login_required
from .services import DIVIDEND_GROUPS, TOSS_CATEGORIES

bp = Blueprint('web', __name__)
FINANCE_SECTIONS = {
    '가계부 및 예산': {
        'budgets': '월별 예산',
        'actuals': '실제 수입·지출',
    },
    '자산 및 정산': {
        'assets': '자산과 부채',
        'investments': '투자',
        'dividends': '배당',
        'history': '이력과 월마감',
        'tax': '연말정산',
    },
}
PAGES = {
    'dashboard': '대시보드',
    **{key: label for pages in FINANCE_SECTIONS.values() for key, label in pages.items()},
    'maple-bosses': '메이플 보스',
    'settings': '설정',
}


@bp.get('/')
def index():
    return redirect(url_for('web.page', page='dashboard'))


@bp.get('/<page>')
@login_required
def page(page):
    if page not in PAGES:
        abort(404)
    asset_version = current_app.extensions['deployment_runtime']['commit']
    section = next((name for name, pages in FINANCE_SECTIONS.items() if page in pages), None)
    section_pages = FINANCE_SECTIONS[section] if section else next(iter(FINANCE_SECTIONS.values()))
    return render_template(
        'app.html', asset_version=asset_version, page=page, title=PAGES[page],
        sections=FINANCE_SECTIONS, section=section, section_pages=section_pages,
        demo=current_app.config['DATA_BACKEND'] == 'memory',
        toss_categories=TOSS_CATEGORIES, dividend_groups=DIVIDEND_GROUPS,
        actuals_enabled=bool(current_app.config['CLEV_BACKUP_FOLDER_ID']) and current_app.config['DATA_BACKEND'] == 'sheets',
        writes=current_app.config['WRITES_ENABLED'],
    )
