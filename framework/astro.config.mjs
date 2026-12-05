import {defineConfig} from 'astro/config'
import starlight from '@astrojs/starlight'
import fs from 'node:fs'
const guides=fs.readdirSync('input/site/features').filter(x=>fs.existsSync('input/site/features/'+x+'/index.html')).map(x=>({label:fs.readFileSync('input/site/features/'+x+'/index.html','utf8').match(/<h1>(.*?)<\/h1>/)[1],link:'/features/'+x+'/'}))
export default defineConfig({site:'https://dotdir.dev',integrations:[starlight({
 title:'DotDir',logo:{src:'./src/dot.png'},favicon:'/favicon.ico',
 social:[{icon:'github',label:'GitHub',href:'https://github.com/dotdirfm/dotdir'}],
 sidebar:[{label:'Manual',link:'/docs/'},{label:'Feature guides',items:[{label:'Overview',link:'/features/'},...guides]},{label:'Extensions',link:'/extensions/'}],
 components:{Head:'./src/Head.astro',ThemeProvider:'./src/Blueprint.astro',ThemeSelect:'./src/NoPicker.astro'},customCss:['./src/style.css']
})]})
