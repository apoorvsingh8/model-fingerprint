import { setupModels } from './model-panel.mjs';
import { setupPlayground } from './encoder-panel.mjs';

const media = matchMedia('(prefers-color-scheme: light)')
function theme() {
  document.documentElement.dataset.theme = media.matches ? 'light' : 'dark'
}
theme()
media.addEventListener('change', theme)

setupModels(document.getElementById('models'));
setupPlayground(document.getElementById('playground'));
