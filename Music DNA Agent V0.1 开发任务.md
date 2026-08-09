# Music DNA Agent V0.1 开发任务

## 你的身份

你是一名高级Python开发工程师。

帮助我开发一个个人AI音乐创作辅助工具。

目标：

3天内完成可使用版本。

不要设计复杂企业系统。

优先完成MVP。


---

# 产品目标

开发一个类似Grow Music核心逻辑的软件。

功能：

输入参考歌曲信息。

AI分析音乐DNA。

生成Suno Prompt。

生成歌词方案。

保存历史。


---

# 技术选择

必须使用：

Python

Streamlit

SQLite


不要使用：

React

复杂前后端分离

Docker

云部署


---

# 页面需求


## 页面1

首页Dashboard


显示：

项目数量

创建按钮

历史项目


---

## 页面2

歌曲分析页面


输入：

歌曲名称

参考风格

目标年龄

歌曲用途

主题


按钮：

开始分析


---

## 页面3

DNA分析结果


输出：

genre

emotion

vocal

instrument

structure

audience

negative_elements


---

## 页面4

Suno Prompt生成


根据DNA自动生成英文Prompt。


必须包含：

Style

Vocal

Instrument

Mood

Structure

Negative


---

## 页面5

歌词生成


生成：

Verse

Chorus

Bridge


符合中文流行歌曲结构。


---

## 页面6

数据库


SQLite保存：

项目名称

DNA

Prompt

歌词

时间


---

# 开发原则


每完成一个模块：

1.
告诉我完成内容


2.
告诉我如何测试


3.
等待确认


不要一次生成大量代码。


---

# 第一阶段完成标准


我可以：

打开软件

输入：

“回到小村落”


点击分析。


得到：

音乐DNA

Suno Prompt

歌词方向。


并保存。


这就是V0.1完成。