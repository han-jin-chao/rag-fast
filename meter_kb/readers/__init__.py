"""外部内容读取子包：doc 已入库文件全文 / attachment 临时附件解析 / vision 图片理解。

各模块依赖较重（index / 视觉模型），外部请按子模块完整路径导入，避免包初始化连带加载：
    from meter_kb.readers.doc import read_document_text
    from meter_kb.readers.attachment import extract_text, is_image, is_supported
    from meter_kb.readers.vision import describe_image
"""
