"""Generate the two Chinese DOCX handoff guides using only the Python stdlib."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape
import zipfile

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs" / "guides"


def p(text: str, style: str = "Normal") -> str:
    return f'<w:p><w:pPr><w:pStyle w:val="{style}"/></w:pPr><w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'


def table(rows: list[list[str]]) -> str:
    border = '<w:tblBorders><w:top w:val="single" w:sz="4" w:color="9FBAD0"/><w:left w:val="single" w:sz="4" w:color="9FBAD0"/><w:bottom w:val="single" w:sz="4" w:color="9FBAD0"/><w:right w:val="single" w:sz="4" w:color="9FBAD0"/><w:insideH w:val="single" w:sz="4" w:color="D6E0E8"/><w:insideV w:val="single" w:sz="4" w:color="D6E0E8"/></w:tblBorders>'
    out = ['<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/>' + border + '</w:tblPr>']
    for ri, row in enumerate(rows):
        out.append('<w:tr>')
        for value in row:
            fill = '<w:shd w:fill="DCEAF4"/>' if ri == 0 else ''
            out.append('<w:tc><w:tcPr><w:tcW w:w="0" w:type="auto"/>' + fill + '</w:tcPr>' + p(value) + '</w:tc>')
        out.append('</w:tr>')
    out.append('</w:tbl>')
    return ''.join(out)


def document_xml(blocks: list[tuple[str, object]], title: str) -> str:
    body = [p(title, "Title"), p(f"SHEIN AI 挑战赛技术交付｜编制日期：2026 年 11 月 30 日", "Subtitle")]
    for kind, value in blocks:
        if kind == "h":
            body.append(p(str(value), "Heading1"))
        elif kind == "h2":
            body.append(p(str(value), "Heading2"))
        elif kind == "text":
            body.append(p(str(value)))
        elif kind == "bullet":
            body.append(p("• " + str(value)))
        elif kind == "step":
            body.append(p(str(value)))
        elif kind == "table":
            body.append(table(value))  # type: ignore[arg-type]
        elif kind == "code":
            body.append(p(str(value), "Code"))
    body.append('<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="567" w:footer="567" w:gutter="0"/></w:sectPr>')
    return '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>' + ''.join(body) + '</w:body></w:document>'


STYLES = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Aptos" w:eastAsia="Microsoft YaHei"/><w:sz w:val="21"/><w:szCs w:val="21"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="300" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:rPr><w:b/><w:color w:val="17365D"/><w:sz w:val="36"/></w:rPr><w:pPr><w:spacing w:before="240" w:after="200"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="Subtitle"><w:name w:val="Subtitle"/><w:basedOn w:val="Normal"/><w:rPr><w:color w:val="536878"/><w:sz w:val="19"/></w:rPr><w:pPr><w:spacing w:after="300"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:rPr><w:b/><w:color w:val="17365D"/><w:sz w:val="27"/></w:rPr><w:pPr><w:keepNext/><w:spacing w:before="280" w:after="120"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:rPr><w:b/><w:color w:val="1F4E79"/><w:sz w:val="23"/></w:rPr><w:pPr><w:keepNext/><w:spacing w:before="180" w:after="80"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="Code"><w:name w:val="Code"/><w:basedOn w:val="Normal"/><w:rPr><w:rFonts w:ascii="Consolas" w:eastAsia="Microsoft YaHei"/><w:color w:val="333333"/><w:sz w:val="18"/></w:rPr><w:pPr><w:spacing w:before="60" w:after="60"/><w:ind w:left="240"/></w:pPr></w:style>
</w:styles>'''


def write_docx(filename: str, title: str, blocks: list[tuple[str, object]]) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / filename
    content_types = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/><Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/><Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/><Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/></Types>'''
    rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'''
    doc_rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>'''
    core = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"><dc:title>{escape(title)}</dc:title><dc:creator>SHEIN AI Challenge technical materials</dc:creator><dcterms:created xsi:type="dcterms:W3CDTF">2026-11-30T00:00:00Z</dcterms:created></cp:coreProperties>'''
    app = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"><Application>Microsoft Office Word</Application></Properties>'''
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", document_xml(blocks, title))
        zf.writestr("word/styles.xml", STYLES)
        zf.writestr("word/_rels/document.xml.rels", doc_rels)
        zf.writestr("docProps/core.xml", core)
        zf.writestr("docProps/app.xml", app)
    return path


PROJECT_GUIDE = [
    ("text", "用途：指导叶竞楠把已验证的技术事实整理进项目书（任务书）和展示 PPT。它是制作指南，不是代替比赛官方模板的正式申报文件。先核对竞赛通知规定的栏目、页数、字体、文件名和提交格式。"),
    ("h", "一、动笔前先冻结可用事实"),
    ("table", [["事实项", "当前可写内容", "边界/证据"], ["数据", "GLAMI-1M test CSV 116,004 行；85,577 个唯一 image_id；全部行匹配本地图片", "本地盘点报告；仅图文处理演示，不是合规金标准"], ["Agent", "DeepSeek API 接口入口、Mock 流程、GLAMI JSONL 批处理", "Mock 20 条成功；真实 API 等用户填 key 后验证"], ["B001", "按本地规则材料整理 3.0/3.1 JSONL；4 条 smoke 用例通过", "规则来源尚未独立核验为官网发布；smoke 非官方成绩"], ["公开评测", "20 条参考标签已整理", "缺完整审核任务输入和图像，尚无预测和指标"]]),
    ("h", "二、项目书/任务书建议结构"),
    ("table", [["章节", "建议写作要点", "证据/图表"], ["项目摘要", "业务问题、目标用户、核心方案、已验证成果", "一张输入—判断—证据—输出流程图"], ["问题与需求", "商品图文审核中信息抽取、规则版本、证据回溯的痛点", "以赛题材料和真实工作流为依据，不推测 SHEIN 内部流程"], ["目标与范围", "商品图文观察 + B001 规则验证 Demo；说明非完整审核产品", "功能边界清单"], ["方案与架构", "输入层、图文观察、结构化事实、版本化规则推理、报告输出", "模块图；标清模型观察与确定性规则层"], ["数据与规则", "GLAMI 作通用图文演示；本地规则材料生成 B001 规则文件", "数据字段、版本、来源与授权说明"], ["实验设计", "20 条 GLAMI Mock 流程、4 条 B001 smoke、13 项自动化测试", "分开汇报测试类型，禁止混称准确率"], ["进度与分工", "叶竞楠单人技术冲刺及 11/30 完成情况", "实际执行记录"], ["风险与计划", "真实 API key、正式任务材料、规则官网出处待补；后续获取后再评测", "依赖项、负责人、完成条件"], ["成果与预算", "写可复现 Demo、代码、规则 JSONL 和文档；预算按真实 API 定价估算", "费用以官方实时价格与实际调用量核算"]]),
    ("h", "三、推荐 PPT 结构（10 页，控制 5–7 分钟）"),
    ("table", [["页", "标题/主旨", "建议画面"], ["1", "项目名称与团队", "标题、副标题、成员；少量文本"], ["2", "问题与目标", "审核信息流示意；讲清本项目解决的具体技术点"], ["3", "方案概览", "商品图文→观察事实→规则版本→结果与依据"], ["4", "系统架构", "GLAMI/赛题输入两条分支；观察层和规则层分层"], ["5", "数据与规则", "GLAMI 数据盘点卡片 + B001 版本阈值对照"], ["6", "Demo 演示", "真实运行截图；标明 Mock 或真实 API"], ["7", "实验与验证", "9 项单测、4 条 smoke、20 条 Mock；分栏且注明不是官方指标"], ["8", "结果与限制", "GLAMI 不能评价合规；无真实 key、无完整公开评测材料"], ["9", "计划与可行性", "取得 key/材料后先验证 API，再跑公开评测"], ["10", "总结与答疑", "已交付、待补依赖、下一步"]]),
    ("h", "四、图表与演示素材制作"),
    ("bullet", "架构图用简洁矩形和箭头；实线表示已实现，虚线表示待外部凭证/材料接入。"),
    ("bullet", "Demo 截图从实际运行采集，截图旁写清日期、Mock/API 模式、样本数和错误数。"),
    ("bullet", "规则版本对照表只展示已核对条款，如 B001 的 90mm 样例在 3.0 与 3.1 的判定差异，并注明根据本地提供资料转录。"),
    ("bullet", "不展示真实 API key、`.env`、个人账户信息、原始大数据包或未经允许传播的商品图。"),
    ("h", "五、必须保持的表述边界"),
    ("bullet", "可写：20 条 GLAMI 样本 Mock 流程成功；4/4 本地规则 smoke 通过；13 项自动化测试通过。"),
    ("bullet", "不可写：GLAMI 合规识别准确率、官方评测成绩、真实 DeepSeek 联调成功（在没有运行日志前）。"),
    ("bullet", "把结果写为工程验证，不外推成业务效果；把规则 JSONL 标为本地材料整理版，不冒称官网正式规则包。"),
    ("h", "六、交稿前核查清单"),
    ("bullet", "是否套用官方项目书/任务书模板，页数和命名是否符合赛题要求？"),
    ("bullet", "PPT 上每个数字是否可回到输出文件或测试日志？真实 API 是否标记实际调用日期和样本数？"),
    ("bullet", "是否区分已完成、待 API key、待公开材料三类状态？"),
    ("bullet", "图表字体、颜色、页脚、版本号一致；所有图片有来源说明；无密钥和个人隐私？"),
    ("bullet", "最终由叶竞楠核对技术事实，再由报名/材料负责人按官方要求确认提交。"),
    ("h", "七、建议制作节奏"),
    ("step", "1. 先按官方模板建项目书与 PPT 大纲，只填事实表中已确认内容。"),
    ("step", "2. 运行 Mock/API Demo 并保存日志、截图；真实 API 尚未跑通时把状态写为待验证。"),
    ("step", "3. 根据最终实验结果补充实验章节，不为凑完整而制造标签或指标。"),
    ("step", "4. 逐页做一致性核对：项目书技术路线、PPT图示、代码入口和演示口径一致。"),
    ("text", "当前配套代码与运行事实见同目录 README、技术任务执行记录、outputs/glami_local/dataset_inspection.json 和 outputs/b001_eval/report.json。"),
]

API_GUIDE = [
    ("text", "本指南演示如何在本地安全填入 DeepSeek API key，并让已下载 GLAMI-1M 的 5 条图文样本经过真实视觉观察和文本风险线索提取。真实模型调用会产生费用；没有密钥时先使用 Mock 验证链路。模型输出是观察草稿，不是合规结论。"),
    ("h", "一、开始前准备"),
    ("bullet", "Windows 10/11，Python 3.10 或以上；本交付已用 Python 3.11 验证。"),
    ("bullet", "已下载数据默认位于 E:\\shein比赛\\GLAMI-1M-dataset，含 GLAMI-1M-test.csv 和 images 文件夹。"),
    ("bullet", "在 DeepSeek 官方平台（https://platform.deepseek.com/）创建/查看 API key，并确认账户可用额度和最新计费；官方文档：https://api-docs.deepseek.com/ 。"),
    ("bullet", "官方视觉输入说明：https://api-docs.deepseek.com/guides/vision/ 。当前模板使用模型别名 deepseek-flash 和 base URL https://api.deepseek.com；调用前以官方更新日志为准。"),
    ("h", "二、配置密钥（密钥只留本机）"),
    ("step", "1. 打开 PowerShell，进入交付目录："),
    ("code", "Set-Location 'E:\\shein比赛\\Agent技术任务_11.28-11.30'"),
    ("step", "2. 复制配置模板："),
    ("code", "Copy-Item .\\.env.example .\\.env"),
    ("step", "3. 用记事本编辑 `.env`，至少填入 `SHEIN_API_KEY=你的真实密钥`，保存。`SHEIN_VLM_MODEL` 和 `SHEIN_LLM_MODEL` 默认是 `deepseek-flash`；API base 默认 https://api.deepseek.com。"),
    ("step", "4. `.env` 已列入 `.gitignore`。不要把 key 粘贴到聊天、截图、项目书、PPT 或公开仓库；不要把 `.env` 发给其他人。"),
    ("h", "三、先跑 Mock，再用 1–5 条真实图片试跑"),
    ("h2", "Mock 验证，不调用 API"),
    ("code", "powershell -NoProfile -ExecutionPolicy Bypass -File .\\run_glami_local.ps1 -Limit 20 -Provider mock"),
    ("text", "预期：status=ok、count=20、errors=0。输出在 outputs/glami_local/mock_results.jsonl。Mock 内容是固定占位，不是模型结果。"),
    ("h2", "真实 DeepSeek 图文调用"),
    ("code", "powershell -NoProfile -ExecutionPolicy Bypass -File .\\run_glami_local.ps1 -Limit 5 -Provider api"),
    ("text", "脚本从 CSV 抽取前 5 条带图片样本，先调用视觉模型描述可见信息，再调用文本模型抽取待核实宣称。结果保存在 outputs/glami_local/api_results.jsonl。建议首次只用 1 条，确认费用、网络和输出后再扩到 5 条。"),
    ("h", "四、结果判读与复现"),
    ("bullet", "正常结果 status 为 observations_only；image_observation 是视觉描述，text_observation 是 JSON 风险线索。"),
    ("bullet", "程序不会输出 pass/reject/ambiguous 合规结论；GLAMI 类别标签不是合规金标准。"),
    ("bullet", "`elapsed_seconds` 是本地请求耗时；运行日志、样本数、模型别名和日期需一起记录，避免把 Mock 与真实 API 混淆。"),
    ("bullet", "每条记录进行两次模型调用（图像观察一次、文本分析一次）；控制 limit 可控制调用量与费用。"),
    ("h", "五、常见问题"),
    ("table", [["表现", "排查方式"], ["API key is missing / HTTP 401", "检查 `.env` 文件名、路径、等号后是否已粘贴有效 key；确认 key 未多空格或过期。"], ["HTTP 402 / insufficient balance", "查看官方账户额度、计费和充值状态；这不是代码规则判断结果。"], ["HTTP 429", "查看请求频率/额度限制；减小 Limit，稍后再试。"], ["HTTP 400 / unsupported image", "确认是 JPEG/PNG/GIF/WebP；图片不超过 32 MiB；查看模型名和官方视觉接口格式。"], ["API connection failed / timeout", "确认网络可达、base URL 为 https://api.deepseek.com，必要时调整 SHEIN_API_TIMEOUT。"], ["图片不存在", "检查 CSV 和 images 路径；CSV image_file 列是旧 Linux 路径，代码根据 image_id 在本地 images 文件夹查找。"], ["输出是 Mock", "命令必须使用 -Provider api；Mock/API 的 JSONL 输出文件名不同。"]]),
    ("h", "六、可选：单条样例 API 运行"),
    ("text", "sample_input.json 默认不带图片。若需要单条真实图文调用，可复制该 JSON，将 image_path 改为一张实际图片的绝对路径，再执行："),
    ("code", "python .\\src\\shein_agent.py --input .\\sample_input.json --provider api --output .\\outputs\\single_api.json"),
    ("h", "七、测试与交付记录"),
    ("code", "python -m unittest discover -s .\\tests -v"),
    ("text", "测试只在本地验证请求构造、图片格式处理、规则推理与协议，不会真实联网或扣费。交付/演示时保存 API 调用时间、limit、成功/失败数、耗时摘要与脱敏结果；不得记录 key。"),
    ("h", "八、安全与数据边界"),
    ("bullet", "真实商品图片和文本会发送给模型服务处理；确认你有权使用这些材料，并遵循竞赛和平台条款。"),
    ("bullet", "只选少量演示样本；不把整套 85,577 张图逐张上传。"),
    ("bullet", "`.env` 泄露时立即在平台撤销/轮换 key，并清理相关输出或共享副本。"),
    ("bullet", "GLAMI 演示用于图文读入/API 链路；正式 B001 评测需对应赛题材料和官方参考标签。"),
]


if __name__ == "__main__":
    a = write_docx("项目任务书与PPT制作生成指导.docx", "项目任务书与 PPT 制作生成指导", PROJECT_GUIDE)
    b = write_docx("DeepSeek真实API演示Demo操作指南.docx", "DeepSeek 真实 API 演示 Demo 操作指南", API_GUIDE)
    print(a)
    print(b)
