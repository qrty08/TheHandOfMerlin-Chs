# The Hand of Merlin 简体中文完全汉化补丁 (Simplified Chinese)

《梅林之手》（*The Hand of Merlin*）100% 全文本简体中文汉化补丁，**零原版文件修改**，完整保留 Steam 成就与游戏文件完整性。

## 汉化范围（24,847 条游戏正文 100%）

| 层级 | 已汉化 / 总计 | 覆盖率 | 说明 |
| :--- | ---: | ---: | :--- |
| `tier1_ui` | **1,734 / 1,734** | **100.0%** | 主菜单、设置面板、铁匠铺与装备 UI、大地图节点提示、结算与系统弹窗 |
| `tier2_gameplay` | **2,772 / 2,772** | **100.0%** | 全部技能、升级、状态效果、遗物、成就、守护核心与难度修正 |
| `tier3_story` | **20,341 / 20,341** | **100.0%** | 全部随机遭遇事件、任务剧情、角色对话、选项分支、结局与过场字幕 |
| `tier4_legacy_engine` | 26 / 793 | 3.3% | 仅保留引擎底层残留的旧版 Serious Sam / Talos Principle 无关词条 |

- **校验状态**：全部 25,640 条词库均通过 XML/HTML 标签、占位符（`%1` / `{Damage}` / `{plcmd...}`）、单行转义及官方内置简体中文字库 `FallbackChs.fnt`（文鼎新宋，15,464 汉字）覆盖检查。
- **实机验证**：已在未修改的原版 `Merlin.exe`（2560×1440 全屏）实机验证通过。

---

## 安装方式

### 方式一：正版直装（推荐，保留 Steam 成就）

1. 前往 [Releases](https://github.com/qrty08/TheHandOfMerlin-Chs/releases/latest) 下载 `TheHandOfMerlin_ChsMod.zip`。
2. 解压后将以下 4 个文件放入游戏根目录（与 `Bin\`、`Content\` 同级）：
   - `Bin\x64\msimg32.dll`
   - `Content\Merlin\Scripts\Startup\00_Chs.lua`
   - `Content\Merlin\Locales\chs\Language.nfo`
   - `Content\Merlin\Locales\chs\translation_All.txt`
3. 直接通过 Steam 正常启动游戏即可（无需切换 Moddable 模式）。

### 方式二：配合 Steam 创意工坊使用

Steam 创意工坊仅挂载 `.gro` 资源包，无法自动将 DLL 部署到 `Bin\x64\`。若你通过 Steam 创意工坊订阅本汉化模组，请额外从 [Releases](https://github.com/qrty08/TheHandOfMerlin-Chs/releases/latest) 下载 **`msimg32.dll`**（5 KB），放入：

```text
<游戏根目录>\Bin\x64\msimg32.dll
```

### 卸载方式

删除上述 4 个新增文件（或取消订阅创意工坊模组并删除 `Bin\x64\msimg32.dll`）即可 100% 恢复原版英文。

---

## 为什么需要 `msimg32.dll`？（技术原理与安全性说明）

*The Hand of Merlin* 基于 Serious Engine 4 开发，其主程序 `Merlin.exe` 与 `Merlin_Unrestricted.exe` 中的 `IsPrintableWChar(wchar_t)` 函数硬编码了仅放行 `<= U+050F` 和 `U+2000..U+206F` 的白名单，导致所有汉字在 `CFormattedText::Layout` 排版时被误判为不可打印字符并截断（尽管同一函数内已经实现了 `chs;cht;jpn;kor` 自动换行逻辑）。

本仓库提供的 **`msimg32.dll`** 仅有 **5 KB**，完全零 CRT 依赖，只导入 `KERNEL32.dll`，源码已完全公开在 [`proxy/`](proxy/) 目录中：
- 透明转发系统 `System32\msimg32.dll` 的 5 个原生导出函数；
- 仅在 `Merlin.exe` / `Merlin_Unrestricted.exe` 进程内（自动跳过编辑器 `Merlin_SeriousEditor.exe`）通过 29 字节特征码定位 `IsPrintableWChar`，在内存中将 3 字节 `cmovae eax, edx` (`0F 43 C2`) 改为 `nop` (`90 90 90`)；
- **不修改任何磁盘上的官方 EXE 或 `.gro` 文件**，安全透明，可自行运行 `proxy/build_proxy.bat` 从源码编译复现。

---

## 目录结构

- `proxy/msimg32.c`、`proxy/msimg32.def`、`proxy/build_proxy.bat`：5 KB 运行时补丁完整源码与 MSVC 编译脚本
- `scripts/extract_corpus.py`：游戏全量文本提取与分级脚本
- `scripts/build_mod.py`：译文校验（标签/占位符/字库覆盖）、编译、安装与打包脚本
- `glossary.json`：统一中英文术语表

## 许可协议

本仓库中的工具脚本与代理 DLL 源码以 [MIT License](LICENSE) 开源。游戏原始文本与资源版权归属原开发商 Croteam / Room-C Games 与发行商 Versus Evil。
