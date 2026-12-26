import { Upload } from 'antd';
import { CloudUploadOutlined } from '@ant-design/icons';
import { SectionCard } from '../../../components/ui';

interface UploadPanelProps {
  uploading: boolean;
  onUpload: (file: File) => void;
}

/** 上传子区块：桌面端「我的文件」tab 顶部的拖拽上传区 */
export default function UploadPanel({ uploading, onUpload }: UploadPanelProps) {
  return (
    <SectionCard title="上传文件" description="上传后进入待审核状态，审核通过才会入库">
      <Upload.Dragger
        multiple
        showUploadList={false}
        disabled={uploading}
        beforeUpload={(file) => {
          onUpload(file);
          return false;
        }}
      >
        <p className="ant-upload-drag-icon">
          <CloudUploadOutlined />
        </p>
        <p className="ant-upload-text">点击或拖拽文件到此处上传</p>
        <p className="ant-upload-hint">支持 PDF / DOCX / XLSX / PPTX，单文件最大 50MB</p>
      </Upload.Dragger>
    </SectionCard>
  );
}
