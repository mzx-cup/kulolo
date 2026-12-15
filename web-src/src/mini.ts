import { createApp } from "vue";
import MiniApp from "./mini/MiniApp.vue";
// Vite 开发模式按页面加载样式，小窗也需要主入口的主题变量和基础样式。
import "./styles/main.scss";
import "./mini/_mini.scss";

/* 小窗是独立入口：不挂主窗口那套 App（舞台、目录、模态都在那边），
   只复用 lib/api、lib/storage、actions/oobe 这些没有副作用的模块。 */
createApp(MiniApp).mount("#app");
