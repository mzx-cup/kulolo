# assets

打包用的静态资源。

## 开屏动画

`miyu-loader.png`（文件名沿用，内容已是 Codi）从 [springtiger07 / codex-chibi-girl-pets](https://github.com/springtiger07/codex-chibi-girl-pets) 的 `Codi/spritesheet.webp` 裁出 waiting、wave、jump 三组并转换为 PNG。安装向导的 `wizard-*.png` 又从这张图集裁切、缩放并加上粉紫背景与文案。更新弹窗使用同一图集的 `web-src/public/miyu-update.png`，悬浮进度条用 `web-src/public/miyu-update-dock.png`（由 `tools/make_miyu_sprite.py` 烘焙）。Codi Codex Pet by Ryu JaeHyun, licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。原项目的 [素材许可](https://github.com/springtiger07/codex-chibi-girl-pets/blob/main/LICENSE.md) 随此说明保留。

## 图标

| 文件 | 说明 |
|---|---|
| `icon-source.jpg` | 源图：库洛米插画（1254×1254），改图标就换这张 |
| `app.ico` | 生成的多尺寸图标，`build_exe.py` 打包时自动带走 |
| `app.png` | 256px 单张，给网页 favicon / README 用 |

改完源图重新生成：

```
python tools/make_icon.py
```

`app.ico` 里有 9 个尺寸（16/20/24/32/40/48/64/128/256），分两档画法：

- **32px 及以上**：完整插画，脸居中、帽尖和蝴蝶结都在画面里；
- **24px 及以下**：只留额头上那枚粉色骷髅徽章——插画细节太碎，
  直接缩到 24px 以下会糊成一团粉色，骷髅反而一眼能认出来。

所有尺寸都是圆角 + 一圈很淡的白边，深色任务栏上不会和背景糊在一起。
