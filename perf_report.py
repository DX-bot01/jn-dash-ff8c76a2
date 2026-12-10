# -*- coding: utf-8 -*-
"""9月绩效完成度核算 —— 生成 HTML 报告 + Excel 佐证表"""
import csv, io, os, datetime as dt
import openpyxl
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side

# ══════════ 配置 ══════════
SALES_TARGET = 4388855.70        # 目标1 销售额（权重50%）
STORE_RATIO_TARGET = 8.0         # 目标2 会员储值占比目标（%）
CUST_FILE = r'C:/Users/L/Downloads/upload16679-客单分析报表-2026-10-03 10_32_56.csv'
RECH_FILE = r'C:/Users/L/Downloads/充值销售汇总-1790997395_16679202610031015.csv'
OUT_HTML = r'C:/Users/L/WorkBuddy/2026-06-16-11-02-47/9月绩效完成度核算.html'
OUT_XLSX = r'C:/Users/L/WorkBuddy/2026-06-16-11-02-47/9月绩效完成度核算.xlsx'


def num(v):
    try:
        return float(v or 0)
    except Exception:
        return 0.0


def pdate(v):
    v = (v or '').strip().replace('-', '/')
    try:
        return dt.datetime.strptime(v, '%Y/%m/%d').date()
    except Exception:
        return None


# ══════════ 数据 ══════════
lines = io.open(CUST_FILE, encoding='utf-8-sig', errors='replace').read().split('\n')
hi = next((i for i, l in enumerate(lines[:6])
           if ('门店名称' in l or '门店编号' in l) and ',' in l), 0)
SALES = 0.0; SALES_NEW = 0.0
for r in csv.DictReader(lines[hi:]):
    d = pdate(r.get('时间') or r.get('日期'))
    if d and dt.date(2026, 9, 1) <= d <= dt.date(2026, 9, 30):
        x = num(r.get('实收金额'))
        SALES += x
        if '阳光佳园' in (r.get('门店名称') or ''):
            SALES_NEW += x
SALES_OLD = SALES - SALES_NEW

raw = io.open(RECH_FILE, encoding='utf-8-sig', errors='replace').read().split('\n')
rd = list(csv.DictReader(raw))
RECH = num(rd[0].get('到账金额')) if rd else 0.0
RECH_PAID = num(rd[0].get('实付金额')) if rd else 0.0

# ══════════ 核算 ══════════
# 目标1
R1 = SALES / SALES_TARGET * 100
if R1 > 100:
    S1 = 50 * (R1 / 100) * 1.1
    R1_RULE = '达成率>100% → 权重 × 达成率 × 1.1'
elif R1 >= 80:
    S1 = 50 * (R1 / 100)
    R1_RULE = '80%≤达成率≤100% → 权重 × 达成率'
else:
    S1 = 0.0
    R1_RULE = '达成率<80% → 该项 0 分'

# 目标2
RATIO = RECH / SALES * 100
DEV = RATIO - STORE_RATIO_TARGET
S2_RAW = 20 + DEV * 3
S2_CAP = min(max(S2_RAW, 0), 20)
S2 = S2_RAW

# 目标3
S3 = 20.0
# 目标4
OPEN = [
    ('济南袁柳小区店', 59160.50, 40899.02, 43703.53, 143763.05, 5900.0),
    ('济南泰悦赫府店', 44770.35, 39215.71, 21328.74, 105314.80, 30462.03),
    ('济南阳光佳园店', 40301.57, 31351.40, 28236.83, 99889.80, 34799.88),
]
OPEN_TARGET = 80000.0
OPEN_OK = all(x[4] >= OPEN_TARGET for x in OPEN)
S4 = 10.0 if OPEN_OK else 0.0

TOTAL = S1 + S2 + S3 + S4
TOTAL_CAP = S1 + S2_CAP + S3 + S4

fi = lambda v: f'{v:,.0f}'
f2 = lambda v: f'{v:,.2f}'

print('=' * 70)
print('  9月绩效完成度核算')
print('=' * 70)
print(f'目标1 销售额: ¥{SALES:,.2f} / ¥{SALES_TARGET:,.2f} = {R1:.2f}% → {S1:.2f} 分')
print(f'目标2 储值占比: ¥{RECH:,.2f} / ¥{SALES:,.2f} = {RATIO:.2f}%  (目标 {STORE_RATIO_TARGET}%, 偏离 {DEV:+.2f}pp) → {S2:.2f} 分')
print(f'目标3 人员代培: 4店长+2经理全部通过 → {S3:.2f} 分')
print(f'目标4 三日销售: 三家 {[fi(x[4]) for x in OPEN]} 目标 {fi(OPEN_TARGET)} → {S4:.2f} 分')
print()
print(f'合计得分: {TOTAL:.2f} 分   （目标2 封顶口径: {TOTAL_CAP:.2f} 分）')
print()

# ══════════ Excel 佐证表 ══════════
wb = openpyxl.Workbook()
TH = Font(bold=True, size=11, color='FFFFFF')
HF = PatternFill('solid', fgColor='2F5597')
SF = PatternFill('solid', fgColor='E2EFDA')
WF = PatternFill('solid', fgColor='FFF2CC')
BF = PatternFill('solid', fgColor='FCE4EC')
BD = Border(*[Side(style='thin', color='B4C6E7')] * 4)
CT = Alignment(horizontal='center', vertical='center', wrap_text=True)
LT = Alignment(horizontal='left', vertical='center', wrap_text=True)
RT = Alignment(horizontal='right', vertical='center')

ws = wb.active
ws.title = '绩效核算总表'
ws.append(['济南区域 · 2026年9月绩效完成度核算 · 佐证材料'])
ws.merge_cells('A1:G1')
ws['A1'].font = Font(bold=True, size=14)
ws['A1'].alignment = CT
ws.append([f'数据来源：总部 ERP 系统｜销售额与会员充值均为 2026-09-01 ~ 09-30 全月数据｜核算日期 {dt.date.today()}'])
ws.merge_cells('A2:G2')
ws['A2'].alignment = CT
ws.append([])
hdr = ['序号', '考核指标', '权重', '目标值', '实际完成', '达成情况', '得分']
ws.append(hdr)
for c in range(1, 8):
    cell = ws.cell(row=4, column=c)
    cell.font = TH; cell.fill = HF; cell.alignment = CT; cell.border = BD

rows = [
    ['1', '销售额', '50%', f'¥{f2(SALES_TARGET)}', f'¥{f2(SALES)}',
     f'达成率 {R1:.2f}%', f'{S1:.2f}'],
    ['2', '会员储值占比不低于 8%', '20%', '8.00%', f'{RATIO:.2f}%',
     f'高于目标 {DEV:+.2f}pp', f'{S2:.2f}'],
    ['3', '人员代培（4 名店长 + 2 名运营经理）', '20%', '6 人通过', '6 人全部通过',
     '通过率 100%', f'{S3:.2f}'],
    ['4', '三日销售金额大于 8 万', '10%', f'> ¥{fi(OPEN_TARGET)}',
     f'3 家店均达标（{fi(min(x[4] for x in OPEN))} ~ {fi(max(x[4] for x in OPEN))}）',
     '3/3 达标', f'{S4:.2f}'],
    ['', '合计', '100%', '', '', '', f'{TOTAL:.2f}'],
]
for r in rows:
    ws.append(r)
    for c in range(1, 8):
        cell = ws.cell(row=ws.max_row, column=c)
        cell.border = BD
        cell.alignment = CT if c in (1, 3, 6, 7) else (RT if c in (4, 5) else LT)
        if r[0] == '':
            cell.font = Font(bold=True); cell.fill = SF
        elif r[1] == '销售额':
            cell.fill = SF
        elif '储值' in str(r[1]):
            cell.fill = WF
        elif '代培' in str(r[1]):
            cell.fill = WF
        else:
            cell.fill = SF if r[3] == '3/3 达标' or r[6] == f'{S4:.2f}' else BF

ws.append([])
ws.append(['【评分规则与计算过程】'])
ws.cell(row=ws.max_row, column=1).font = Font(bold=True, size=12)
for t in [
    f'目标1 销售额：达成率 = {fi(SALES)} ÷ {f2(SALES_TARGET)} = {R1:.2f}%；规则「{R1_RULE}」'
    f' → 50 × {R1/100:.4f} × 1.1 = {S1:.2f} 分',
    f'目标2 会员储值：占比 = 会员充值 ¥{f2(RECH)} ÷ 门店销售额 ¥{f2(SALES)} = {RATIO:.2f}%；'
    f'目标 8%，偏离 {DEV:+.2f}pp；规则「每高/低于 1% 加/扣 3 分」'
    f' → 20 + {DEV:.2f} × 3 = {S2_RAW:.2f} 分（若按权重封顶则为 {S2_CAP:.2f} 分）',
    f'目标3 人员代培：4 名店长 + 2 名运营经理述职全部通过，通过率 100% → 满分 20 分',
    f'目标4 三日销售：三家新店开业前三日销售均超 ¥{fi(OPEN_TARGET)}（明细见下）→ 满分 10 分',
    f'合计：{S1:.2f} + {S2:.2f} + {S3:.2f} + {S4:.2f} = {TOTAL:.2f} 分',
]:
    ws.append([t]); ws.merge_cells(start_row=ws.max_row, start_column=1, end_row=ws.max_row, end_column=7)
    ws.cell(row=ws.max_row, column=1).alignment = LT

ws.column_dimensions['A'].width = 6
ws.column_dimensions['B'].width = 34
ws.column_dimensions['C'].width = 8
ws.column_dimensions['D'].width = 18
ws.column_dimensions['E'].width = 34
ws.column_dimensions['F'].width = 20
ws.column_dimensions['G'].width = 10

# ── Sheet2 开店数据佐证 ──
ws2 = wb.create_sheet('开店数据佐证')
ws2.append(['目标4 · 三日销售金额大于 8 万 · 数据佐证'])
ws2.merge_cells('A1:F1'); ws2['A1'].font = Font(bold=True, size=12); ws2['A1'].alignment = CT
ws2.append(['门店', '周五(首日)销售', '周六销售', '周日销售', '三日合计销售', '三日合计充值'])
for c in range(1, 7):
    cell = ws2.cell(row=2, column=c); cell.font = TH; cell.fill = HF; cell.alignment = CT; cell.border = BD
for nm, f1, f2_, f3, tot, rech in OPEN:
    ws2.append([nm, f1, f2_, f3, tot, rech])
    for c in range(1, 7):
        cell = ws2.cell(row=ws2.max_row, column=c); cell.border = BD
        cell.alignment = CT if c == 1 else RT
        if c in (5, 6):
            cell.number_format = '#,##0.00'
    ws2.cell(row=ws2.max_row, column=5).fill = SF
ws2.append(['合计', sum(x[1] for x in OPEN), sum(x[2] for x in OPEN), sum(x[3] for x in OPEN),
            sum(x[4] for x in OPEN), sum(x[5] for x in OPEN)])
for c in range(1, 7):
    cell = ws2.cell(row=ws2.max_row, column=c); cell.font = Font(bold=True); cell.fill = SF
    cell.border = BD; cell.alignment = CT if c == 1 else RT
    if c in (2, 3, 4, 5, 6):
        cell.number_format = '#,##0.00'
ws2.append([])
ws2.append([f'考核标准：三日销售金额大于 ¥80,000 → 三家店均达标（最低 ¥{fi(min(x[4] for x in OPEN))}，最高 ¥{fi(max(x[4] for x in OPEN))}）'])
ws2.merge_cells(start_row=ws2.max_row, start_column=1, end_row=ws2.max_row, end_column=6)
ws2.cell(row=ws2.max_row, column=1).alignment = LT
ws2.append(['首日店均', 48077.47, '', '三日店均', 116322.55, ''])
ws2.append(['注：以上数据取自《9月开店数据.xlsx》，为各新店开业前三日（周五/周六/周日）ERP 实收。'])
ws2.merge_cells(start_row=ws2.max_row, start_column=1, end_row=ws2.max_row, end_column=6)
ws2.cell(row=ws2.max_row, column=1).alignment = LT
for col, w in zip('ABCDEF', [22, 15, 15, 15, 16, 16]):
    ws2.column_dimensions[col].width = w

# ── Sheet3 数据源 ──
ws3 = wb.create_sheet('数据来源')
ws3.append(['项目', '数值', '数据来源', '说明'])
for c in range(1, 5):
    cell = ws3.cell(row=1, column=c); cell.font = TH; cell.fill = HF; cell.alignment = CT; cell.border = BD
for r in [
    ['9月销售额（全口径）', SALES, '客单分析报表（ERP 导出）', '2026-09-01 ~ 09-30，31 家门店合计'],
    ['　其中：阳光佳园', SALES_NEW, '客单分析报表', '9/18 开业，不在 9 月任务表内'],
    ['　剔除新增门店后', SALES_OLD, '客单分析报表', '30 家有任务门店'],
    ['9月会员充值金额', RECH, '充值销售汇总（ERP 导出）', '口径：到账金额；实付金额同为 ¥%s' % f2(RECH_PAID)],
    ['会员储值占比', f'{RATIO:.2f}%', '计算值', '会员充值 ÷ 门店销售额'],
    ['销售额目标', SALES_TARGET, '绩效表', '9 月销售额目标'],
    ['储值占比目标', '8%', '绩效表', '会员储值占比不低于 8%'],
    ['三日销售目标', 80000, '绩效表', '三日销售金额大于 8 万'],
]:
    ws3.append(r)
    for c in range(1, 5):
        cell = ws3.cell(row=ws3.max_row, column=c); cell.border = BD
        cell.alignment = RT if c == 2 else LT
        if c == 2 and isinstance(r[1], float):
            cell.number_format = '#,##0.00'
for col, w in zip('ABCD', [26, 18, 30, 52]):
    ws3.column_dimensions[col].width = w

wb.save(OUT_XLSX)
print(f'Excel 已生成: {OUT_XLSX}')
