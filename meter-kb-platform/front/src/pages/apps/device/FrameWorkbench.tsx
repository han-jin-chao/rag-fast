import { Alert, Badge, Button, Empty, Input, InputNumber, Select, Space, Tag } from 'antd';
import type { DeviceChannel, DeviceProtocol } from '../../../api/device';
import { DiagList, FieldsTable, HexBlock, ResponsiveTabs, fieldLabelClass, isNumericFieldType } from './common';
import { useFrameWorkbench } from './useFrameWorkbench';
import styles from './ChannelTab.module.css';

interface FrameWorkbenchProps {
  channels: DeviceChannel[];
  protocols: DeviceProtocol[];
  /** 通道打开后展示「下一步」引导 */
  showNextGuide: boolean;
  onNext?: () => void;
}

/** 报文收发工作台：组帧 / 发送 / 报文解析（状态与接口调用见 useFrameWorkbench） */
export default function FrameWorkbench({
  channels,
  protocols,
  showNextGuide,
  onNext,
}: FrameWorkbenchProps) {
  const ctrl = useFrameWorkbench(protocols);
  const selectedChannel = channels.find((c) => c.id === ctrl.channelId);

  const buildPane = (
    <Space direction="vertical" size={12} className={styles.fullWidth}>
      <div className={styles.hintText}>
        按协议 request 字段拼装十六进制报文，结果可填入「发送」页签。
      </div>
      <div>
        <div className={fieldLabelClass}>协议（取 request 字段）</div>
        <Select
          className={styles.control}
          value={ctrl.buildProtoId}
          onChange={(v) => ctrl.loadFields(v)}
          placeholder="选择协议"
          showSearch
          optionFilterProp="label"
          options={protocols.map((p) => ({ value: p.id, label: p.name }))}
        />
      </div>
      {ctrl.fieldsLoading ? (
        <div className={styles.hintText}>字段加载中…</div>
      ) : ctrl.buildFields.length ? (
        <div className={styles.fieldGrid}>
          {ctrl.buildFields.map((f) => (
            <div key={f.name}>
              <div className={fieldLabelClass}>
                {f.label || f.name}
                {f.checksum ? (
                  <Tag color="geekblue" className={styles.checksumTag}>
                    校验
                  </Tag>
                ) : null}
              </div>
              {isNumericFieldType(f.type) ? (
                <InputNumber
                  className={styles.control}
                  value={ctrl.params[f.name] as number | undefined}
                  onChange={(v) => ctrl.setParams((p) => ({ ...p, [f.name]: v ?? '' }))}
                  placeholder={f.defaultValue ?? f.type}
                />
              ) : (
                <Input
                  className={styles.control}
                  value={String(ctrl.params[f.name] ?? '')}
                  onChange={(e) => ctrl.setParams((p) => ({ ...p, [f.name]: e.target.value }))}
                  placeholder={f.defaultValue ?? f.type}
                />
              )}
            </div>
          ))}
        </div>
      ) : (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="选择协议后加载 request 字段" />
      )}
      <div>
        <Button
          type="primary"
          loading={ctrl.buildLoading}
          onClick={ctrl.handleBuild}
          disabled={!ctrl.buildProtoId}
        >
          组帧
        </Button>
      </div>
      {ctrl.buildResult ? (
        <Space direction="vertical" size={12} className={styles.fullWidth}>
          <HexBlock title="组帧结果" text={ctrl.buildResult.hex} />
          {ctrl.buildResult.warnings.length ? (
            <Alert
              type="warning"
              showIcon
              message="组帧警告"
              description={<DiagList errors={[]} warnings={ctrl.buildResult.warnings} />}
            />
          ) : null}
          <FieldsTable fields={ctrl.buildResult.fields} showValue />
        </Space>
      ) : null}
    </Space>
  );

  const sendPane = (
    <Space direction="vertical" size={12} className={styles.fullWidth}>
      <div className={styles.hintText}>把报文发到当前通道，等待设备响应并解析。</div>
      <div>
        <div className={fieldLabelClass}>十六进制报文</div>
        <Input.TextArea
          rows={3}
          value={ctrl.sendHex}
          onChange={(e) => ctrl.setSendHex(e.target.value)}
          className={`mono ${styles.hexInput}`}
          placeholder="68 01 02 03 16 或 6801020316"
        />
        <div className={styles.inlineAction}>
          <Button
            size="small"
            disabled={!ctrl.buildResult?.hex}
            onClick={() => ctrl.buildResult?.hex && ctrl.setSendHex(ctrl.buildResult.hex)}
          >
            填入组帧结果
          </Button>
        </div>
      </div>
      <Space wrap className={styles.sendActions}>
        <InputNumber
          addonBefore="超时"
          addonAfter="ms"
          className={styles.timeoutInput}
          min={100}
          max={60000}
          value={ctrl.sendTimeout}
          onChange={(v) => ctrl.setSendTimeout(v ?? 2000)}
        />
        <Button
          type="primary"
          loading={ctrl.sendLoading}
          onClick={() => ctrl.handleSend(channels)}
        >
          发送
        </Button>
      </Space>
      {ctrl.sendResult ? (
        <Space direction="vertical" size={12} className={styles.fullWidth}>
          <Space wrap>
            {ctrl.sendResult.parseValid === false ? (
              <Tag color="red">解析未通过</Tag>
            ) : ctrl.sendResult.parseValid === true ? (
              <Tag color="green">解析通过</Tag>
            ) : (
              <Tag>未解析</Tag>
            )}
            <Badge
              status={ctrl.sendResult.simulated ? 'processing' : 'success'}
              text={ctrl.sendResult.simulated ? '内置模拟器' : '真实设备'}
            />
            <span className={styles.hintText}>
              耗时 {ctrl.sendResult.latencyMs} ms · 通道 {ctrl.sendResult.channelName}
            </span>
          </Space>
          <HexBlock title="请求" text={ctrl.sendResult.requestHex} />
          <HexBlock title="响应" text={ctrl.sendResult.responseHex} />
          {ctrl.sendResult.parseErrors?.length || ctrl.sendResult.parseWarnings?.length ? (
            <Alert
              type={ctrl.sendResult.parseErrors?.length ? 'error' : 'warning'}
              showIcon
              message="解析诊断"
              description={
                <DiagList
                  errors={ctrl.sendResult.parseErrors ?? []}
                  warnings={ctrl.sendResult.parseWarnings ?? []}
                />
              }
            />
          ) : null}
          <FieldsTable fields={ctrl.sendResult.parsed ?? []} showValue />
        </Space>
      ) : null}
    </Space>
  );

  const parsePane = (
    <Space direction="vertical" size={12} className={styles.fullWidth}>
      <div className={styles.hintText}>仅本地解析一段报文，不发送到设备；协议沿用「组帧」所选。</div>
      <div>
        <div className={fieldLabelClass}>协议</div>
        <div className={styles.readonlyField}>{ctrl.parseProtoLabel}</div>
      </div>
      <div>
        <div className={fieldLabelClass}>section</div>
        <Select
          className={styles.control}
          value={ctrl.parseSection}
          onChange={ctrl.setParseSection}
          options={[
            { value: 'request', label: 'request 请求' },
            { value: 'response', label: 'response 响应' },
          ]}
        />
      </div>
      <div>
        <div className={fieldLabelClass}>十六进制报文</div>
        <Input.TextArea
          rows={4}
          value={ctrl.parseHex}
          onChange={(e) => ctrl.setParseHex(e.target.value)}
          className={`mono ${styles.hexInput}`}
          placeholder="粘贴十六进制报文"
        />
      </div>
      <div>
        <Button type="primary" loading={ctrl.parseLoading} onClick={ctrl.handleParse}>
          解析
        </Button>
      </div>
      {ctrl.parseResult ? (
        <Space direction="vertical" size={12} className={styles.fullWidth}>
          <Tag color={ctrl.parseResult.valid ? 'green' : 'red'}>
            {ctrl.parseResult.valid ? '校验通过' : '校验未通过'}
          </Tag>
          {ctrl.parseResult.errors.length || ctrl.parseResult.warnings.length ? (
            <Alert
              type={ctrl.parseResult.errors.length ? 'error' : 'warning'}
              showIcon
              message="解析诊断"
              description={
                <DiagList errors={ctrl.parseResult.errors} warnings={ctrl.parseResult.warnings} />
              }
            />
          ) : null}
          <FieldsTable fields={ctrl.parseResult.fields} showValue />
        </Space>
      ) : null}
    </Space>
  );

  return (
    <Space direction="vertical" size={16} className={styles.fullWidth}>
      {showNextGuide && onNext ? (
        <Alert
          type="success"
          showIcon
          message="通道已打开，下一步：创建测试方案"
          action={
            <Button type="link" size="small" onClick={onNext}>
              去创建 →
            </Button>
          }
        />
      ) : null}

      <div>
        <div className={fieldLabelClass}>通道（仅已打开的通道可收发）</div>
        <Select
          className={styles.control}
          value={ctrl.channelId}
          onChange={(id) => ctrl.handleSelectChannel(id, channels)}
          placeholder="选择通道"
          options={channels.map((c) => ({
            value: c.id,
            label: `${c.name}（${c.port}）${c.status === 1 ? '' : ' · 未打开'}`,
            disabled: c.status !== 1,
          }))}
        />
        {selectedChannel ? (
          <div className={styles.hintText}>
            当前通道：{selectedChannel.name} · {ctrl.protoName(selectedChannel.protocolId)}
          </div>
        ) : null}
      </div>

      <ResponsiveTabs
        activeKey={ctrl.activeKey}
        onChange={ctrl.setActiveKey}
        items={[
          { key: 'build', label: '组帧', children: buildPane },
          { key: 'send', label: '发送', children: sendPane },
          { key: 'parse', label: '报文解析', children: parsePane },
        ]}
      />
    </Space>
  );
}
