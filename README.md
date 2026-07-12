# wechat_robo

一个基于 `wechat-mcp-macos` 的 macOS 微信桌面端手动发送工具。

它使用 AppleScript / System Events 自动化当前微信窗口：点击输入框、可选触发群成员 `@`、粘贴文本并按 Enter。脚本不会自动搜索或切换群聊，运行前请你手动打开目标聊天窗口。

## 功能

- 发送到当前微信聊天窗口
- 支持多个 `@` 成员：英文逗号或中文逗号分隔
- 支持只 `@` 不带正文
- 支持发送前确认
- 支持剪贴板恢复
- 支持 AppleScript 超时和有限重试
- 支持窗口读取诊断：`--check-window`

## 限制

- `wechat-mcp-macos` 发送方式是 GUI 自动化，不是微信官方后台 API。
- 不能直接发送“第 N 个收藏表情包”，只能发送文本或 Unicode emoji。
- 真正的 `@` 依赖微信候选列表。昵称不唯一、微信卡顿、输入法状态或候选列表刷新慢时，可能选错人。
- 脚本不会自动检测群消息或自动回复，所有发送都需要你主动运行并确认。

## 环境配置

### 1. 创建 conda 环境

```bash
conda create -n wechat-mcp python=3.11 -y
conda activate wechat-mcp
```

如果当前终端找不到 `conda`，先重新打开终端，或执行：

```bash
source ~/.zshrc
```

### 2. 安装依赖

```bash
cd "/Users/fengyuanliu/Desktop/personal info/ApexIn_Interview/wechat_robo"
python -m pip install -r requirements.txt
```

### 3. 配置 macOS 权限

打开：

```text
系统设置 > 隐私与安全性 > 辅助功能
```

给你运行脚本的 App 打开权限，例如 Terminal、iTerm、Cursor 或 VS Code。

如果 `--check-window` 读取窗口失败，也可以在：

```text
系统设置 > 隐私与安全性 > 屏幕录制
```

给同一个 App 打开权限。改完权限后，完全退出并重启终端/App。

## 使用说明

先手动打开微信，并进入目标群聊或联系人窗口。

### 检查是否能读取微信窗口

```bash
python wechat_robo.py --check-window
```

成功时会输出类似：

```text
微信窗口信息：{'x': 580, 'y': 30, 'width': 775, 'height': 623}
```

### 发送默认消息

```bash
python wechat_robo.py
```

默认配置：

- 当前聊天提示：`蘸豆爽`
- 默认 `@` 成员：`Ferry`
- 默认正文：`test`
- 默认发送次数：`1`

### 指定正文

```bash
python wechat_robo.py --text "hello"
```

### 只 @ 人，不带正文

```bash
python wechat_robo.py --mention "Ferry" --text ""
```

### 同时 @ 多个人

```bash
python wechat_robo.py --mention "Ferry,Xuanvan,6t26j." --text "hello"
```

中文逗号也可以：

```bash
python wechat_robo.py --mention "Ferry，Xuanvan，6t26j." --text "hello"
```

### 调整发送次数和间隔

```bash
python wechat_robo.py --count 3 --interval 0.2 --text "hello"
```

脚本会限制最大发送次数，避免误操作。

### 跳过确认

```bash
python wechat_robo.py -y --text "hello"
```

## @ 成员准确性建议

如果 `@` 错人，通常不是 Python 逻辑问题，而是微信候选列表选择不稳定：

- 使用群里唯一的备注名或昵称
- 避免使用太短、太常见的名称
- 先用 `--count 1` 测试
- 如果连续 @ 多人容易错，可以减少成员数量或把名字改得更唯一

## 常见问题

### 为什么会把群名发出去？

本项目不会自动搜索/切换群聊，也不会把 `--chat` 粘贴进微信搜索框。`--chat` 只是发送前的人工确认提示。请先手动打开目标聊天。

### 为什么很快的间隔没有效果？

底层是 macOS GUI 自动化，速度受 AppleScript、微信 UI、输入框渲染、网络同步影响。极短间隔可能被微信吞事件或导致候选列表没刷新。

### 为什么 @ 不是有效提醒？

只有通过微信候选列表选中的成员才是原生 mention。普通粘贴 `@名字` 只是文本，不一定触发提醒。本项目会尝试触发候选列表并 Enter 选择，但无法通过成员 ID 100% 精确指定。
