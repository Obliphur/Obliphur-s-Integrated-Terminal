"""小屋人物的曲线绘制，复用原有骨架坐标、衣层与发色。"""

ILLUSTRATION_JS = r"""
  function illustration(c,wear){
    const {has,shades,cut,twin,silver,expression}=wear;
    const [edge,deep,mid,base,light,shine]=shades;
    const ink='#52323e',skin='#ffe9db',gold='#f6c16b';
    c.lineCap=c.lineJoin='round';
    function paint(p,fill,stroke,width=.42){
      if(fill){c.fillStyle=fill;c.fill(p);}
      if(stroke){c.strokeStyle=stroke;c.lineWidth=width;c.stroke(p);}
    }
    const path=(d,...args)=>paint(new Path2D(d),...args);
    function oval(x,y,w,h,...args){
      const p=new Path2D();p.ellipse(x,y,w,h,0,0,Math.PI*2);paint(p,...args);
    }
    function grad(a,b,...colors){
      const g=c.createLinearGradient(0,a,0,b);
      colors.forEach((v,i)=>g.addColorStop(i/(colors.length-1),v));return g;
    }
    function mirror(s,draw){
      c.save();c.scale(s,1);draw();c.restore();
    }
    // 放射状发丝沟槽与受光细丝，消除纯色光滑头盔感；银紫发适当提高暗沟对比。
    function hairStrands(px,py,arcs,tone=deep,alpha=silver?.42:.30,width=.25){
      c.save();c.globalAlpha*=alpha;
      for(const [cx,cy,ex,ey] of arcs)path(`M${px} ${py} Q${cx} ${cy} ${ex} ${ey}`,null,tone,width);
      c.restore();
    }
    function fall({side,flow,profile,back}){
      if(cut==='short'||cut==='bob')return;
      c.save();c.translate(0,2);c.scale(1.07,1.03);
      const tails=cut==='twin',pony=cut==='pony';
      const tint=twin&&!wear.dyed?'#d9a5ff':light;
      const groove=silver?deep:mid;
      for(const s of [-1,1]){
        if(pony?s===1:profile&&s===side)continue;
        c.save();
        c.translate(pony?-side*15:back?-side*3:0,0);c.scale(pony?-(side||1):s,1);
        if(back&&side)c.scale(side===s ? .84:1.03,1);
        c.transform(1,0,s*flow*.024,1,0,0);
        if(tails){c.translate(profile?10:15,-4);c.scale(profile ? .82:.7,.98);}
        if(pony)c.translate(-12,0);
        // 外轮廓与内侧卷发错开，发尾随步相滞后。
        const veil=grad(6,62,deep,mid,base,mid,deep,base,mid);
        const curl=grad(9,61,mid,light,base,mid,tint,base);
        if(tails)c.transform(1,0,-.06,1,1,0);
        if(tails){
          path('M1 5 C20 -3 25 14 25 23 C26 33 38 35 30 50 Q25 57 31 59 Q23 60 21 54 C20 62 9 63 6 59 Q14 58 12 53 Q6 59 -3 55 Q4 40 1 5Z',veil,deep,.5);
        }else if(silver){
          path('M1 7 C18 -3 21 16 22 25 C22 36 33 37 26 51 Q21 57 25 59 Q19 59 19 54 C18 61 9 63 7 60 Q14 58 12 54 Q7 60 -3 56 Q3 41 1 7Z',veil,deep,.52);
        }else{
          path('M1 7 C19 -4 23 16 24 24 C25 34 37 34 29 49 Q24 56 29 58 Q23 59 22 54 C21 62 10 63 8 60 Q15 58 12 54 Q7 60 -3 56 Q3 41 1 7Z',veil,deep,.5);
        }
        path('M14 9 C21 21 12 28 24 39 C32 48 19 51 23 58 C14 51 26 48 18 42 Q6 30 14 9',curl,groove,.38);
        path('M19 12 C15 32 39 31 26 51 Q30 43 24 38 C14 29 15 21 19 12',veil,groove,.36);
        path('M7 11 C-1 30 23 31 14 46 Q7 54 12 59 C0 51 17 47 9 36 Q1 26 7 11',curl,groove,.36);
        path('M14 31 Q26 46 13 54 Q17 54 20 49 C16 58 11 58 6 56 Q14 56 12 51 Q20 42 14 31',veil,groove,.32);
        path('M18 16 C20 35 33 33 28 45 Q27 38 23 36 Q16 30 18 16 M7 31 Q17 40 11 46 Q14 40 7 31',light);
        path('M21 15 C24 33 37 32 30 47 M12 35 Q23 45 14 50 Q10 55 16 56',null,groove,.34);
        // 发束横向受光，内侧压暗；不同卷度在发尾交错。
        const wave=tails?5.8:silver?1.4:3.8;
        function lock(x,y,bend,wide,len){
          c.save();c.translate(x,y);c.scale(wide,len);
          const ribbon=c.createLinearGradient(-4,0,6,2);
          [deep,mid,base,light,base,mid].forEach((color,i)=>ribbon.addColorStop(i/5,color));
          path(`M-2 0 C-5 11 ${bend+6} 15 3 23 C0 28 -5 31 0 36 C-9 32 -4 26 -2 22 C2 16 -10 11 -2 0`,ribbon,groove,.4);
          path(`M-2 3 C-4 11 ${bend+4} 16 1 23 Q-5 31 -1 34`,null,light,.38);
          path('M-3 7 Q-1 13 1 13 Q-2 9 -3 7 M-2 26 Q-5 30 -3 32Z',shine);
          c.restore();
        }
        lock(22,14,wave,.96,1.22);
        lock(13,20,wave-1,1.12,1.08);
        c.save();c.globalAlpha*=silver?.5:.32;
        path('M10 12 C4 26 22 33 12 49 M17 11 C22 25 32 30 24 47 M6 19 C2 33 11 41 6 55',null,deep,.3);
        c.restore();
        path(`M22 19 C22 32 41 37 29 51 Q25 56 31 57 M13 49 Q6 60 17 61`,null,groove,.34);
        c.restore();
      }
      c.restore();
    }
    // 发束两侧共用根部和尖端。沿中间的曲线插值，画出随发流收细的亮面。
    function tuft(root,a,b,tip,u,v,lit=true){
      const curve=t=>[a[0]+(u[0]-a[0])*t,a[1]+(u[1]-a[1])*t,
        b[0]+(v[0]-b[0])*t,b[1]+(v[1]-b[1])*t];
      function band(lo,hi,color,line,width){
        const [x,y,p,q]=curve(hi),d=new Path2D();
        d.moveTo(...root);d.bezierCurveTo(...curve(lo),...tip);
        d.bezierCurveTo(p,q,x,y,...root);
        paint(d,color,line,width);
      }
      const body=grad(root[1],tip[1],deep,base,mid,deep);
      band(0,1,body,deep,.22);
      c.save();c.globalAlpha*=.34;
      band(.1,.7,grad(root[1],tip[1],mid,lit?light:base,base,mid));
      c.globalAlpha*=.72;
      band(.28,.33,light);band(.79,.86,deep);
      c.restore();
    }
    // 每种脸型分别定义颊宽、下颌深度、眼距、眼高和外眼角倾角。
    function head(model,dir,blink){
      const [cheek,jaw,span,rise,tilt]={
        user:[16.0,30.6,7.05,.80,-.02],claudia:[16.4,30.7,7.20,.88,-.03],
        charlotte:[15.8,30.9,7.00,.84,.01],gemina:[16.5,30.5,7.25,.90,-.02]
      }[model];
      const back=dir.startsWith('n'),profile=dir==='e'||dir==='w';
      const side=dir.endsWith('e')?1:dir.endsWith('w')?-1:0;
      const short=cut==='short',turn=profile?9.5:side?5.0:0;
      // 斜面共用一条面中线，转向只影响轮廓和远眼宽度，不单独平移嘴和下巴。
      const hair=short?grad(-9,30,deep,base,mid,base,mid,deep):grad(-9,30,mid,light,base,mid,deep);
      c.save();c.translate(0,2.2);c.scale(1.13,1.00);
      c.save();if(side<0)c.scale(-1,1);
      if(profile){
        path('M-20.5 11 C-21.6 3 -19 -6 -12.5 -10.5 Q-4 -14.2 5.5 -11.5 C12.5 -9.5 17 -2 18.2 7 Q18.8 12.2 14.5 17.2 L5.8 26.8 Q-3.2 29 -13.2 23.2 Q-17.8 21.5 -19.8 17.5 Q-22 14.5 -20.5 11Z',hair,deep,.48);
      }else{
        path('M0 -7.6 C-7.5 -8.4 -14.8 -4.5 -18.4 2.5 C-21.4 8.5 -21.2 15.8 -18.2 22.0 Q-16 26.6 -10.2 28.5 C-4.5 30.2 4.5 30.2 10.2 28.5 Q16 26.6 18.2 22.0 C21.2 15.8 21.4 8.5 18.4 2.5 C14.8 -4.5 7.5 -8.4 0 -7.6Z',hair,deep,.48);
      }
      if(short&&!profile){
        path('M-17 11 Q-20 20 -15 26 L-15 22 Q-13 28 -9 28 L-9 25 Q0 32 9 26 L8 28 Q15 26 15 20 L17 23 Q20 18 17 11',deep,edge);
      }
      if(!back){
        const face=profile?'M-3.5 9 Q6 0 15.0 10 C16.0 14.5 14.8 18.2 15.2 20.0 C15.5 21.1 16.8 21.9 16.4 22.5 Q16.0 23.0 14.8 23.2 C14.5 24.0 14.7 24.8 14.3 25.2 Q13.9 25.8 14.1 26.4 C13.5 28.4 12.2 30.4 9.8 30.4 C7.0 30.2 3.5 28.8 1.2 27.0 Q0 25.8 -.5 23.8Z':
          side?`M-12.5 10 Q1.5 -2 16.4 10 C17.6 16.5 18.2 22.8 14.6 26.4 C11.4 29.4 7.0 ${jaw} ${turn} ${jaw} C1.6 ${jaw} ${7.5-cheek} 29.0 -9.0 25.6 Q-12.5 21 -12.5 10Z`:
          `M-15.5 10 Q0 -2 15.5 10 Q${cheek+2.4} 23.5 11.2 27.5 C7.2 30.2 2.5 ${jaw} 0 ${jaw} C-2.5 ${jaw} -7.2 30.2 -11.2 27.5 Q-${cheek+2.4} 23.5 -15.5 10Z`;
        path(face,grad(10,32,'#e59179','#ffdec6',skin,'#fff2e8'),'#a4564b',.48);
        if(!profile){
          c.save();c.clip(new Path2D(face));
          for(const s of [-1,1]){
            const x=turn+s*8.8;
            const flush=c.createRadialGradient(x,25.6,0,x,25.6,4.8);
            flush.addColorStop(0,'#ff8b8048');flush.addColorStop(1,'#ff8b8000');
            oval(x,25.6,5.2,2.8,flush);
          }
          c.restore();
        }
        if(profile){
          // 颊侧压暗，鼻梁和下巴保留亮面。
          c.save();c.clip(new Path2D(face));
          const shade=c.createLinearGradient(0,22,11,23);
          shade.addColorStop(0,'#ba564566');shade.addColorStop(1,'#e7907b00');
          c.fillStyle=shade;c.fillRect(-4,9,21,23);
          path('M0 19 Q4 17 7 14 Q4 19 6 24 Q1 22 0 19','#ad534027');
          path('M0 23 Q3 28 12 30 L9 32 L0 28Z','#d0755b30');
          c.restore();
        }
        // 耳根藏在鬓发下，耳垂接入下颌线。
        const ear=profile ? .2:turn-13.2;
        if(short&&!side){
          for(const s of [-1,1])mirror(s,()=>{
            path('M14.3 20.5 C18 18 17.7 25.1 13.5 25',grad(20,25,'#e9a18a',skin),'#b5796c',.35);
            path('M15.1 21.7 Q16.6 21.1 15.2 23.4',null,'#d88c74',.32);
          });
        }
        if(side){
          c.save();c.translate(ear,22);
          path('M1 2.9 Q-1.3 3.2 -2.2 -.5 C-3 -4 1 -3.6 1.4 -1.5',grad(-3,3,'#eeac97',skin),'#b88273',.42);
          path('M-1.3 -.3 Q-1.3 -2 .1 -1.1 L-.5 .6',null,'#d78a78',.43);
          if(has('earrings'))oval(.1,2.7,.92,.92,wear.rim||gold,ink);
          c.restore();
        }
        for(const s of profile?[-1]:[-1,1]){
          const far=side&&s===1,x=profile?10.0:turn+s*span*(far ? .82:1);
          c.save();c.translate(x,profile?21.6:22.6);
          c.rotate(s*tilt);
          c.scale(s*(profile ? .78:far ? .74:1),rise*(expression==='focus' ? .82:1));
          const colors=irises[twin&&s*(side||1)>0?'amber':model];
          const [lash,,,spark]=colors;
          if(blink||expression==='sleep'){
            path('M-3.8 .2 Q0 2.7 4.4 .2',null,lash,.88);
            path('M3.2 .45 l1.1 -.6',null,lash,.38);
          }else if(profile){
            // 侧眼裁剪式多层虹膜 + 柔润上睫毛羽翼，下眼睑近乎隐形。
            const eyeD='M-4.0 .55 Q-2.8 -4.4 3.2 -2.7 L4.3 -.7 Q2.9 3.8 -2.8 2.95Z';
            path(eyeD,'#fffbf7');
            c.save();c.clip(new Path2D(eyeD));
            c.fillStyle=grad(-3.8,-.8,'#b89fb868','#c6b0c400');
            c.fillRect(-5,-5,10,5);
            oval(-.55,.12,2.78,3.28,grad(-3.1,3.35,lash,lash,colors[1],colors[2],spark));
            oval(-.85,-.22,1.4,2.05,lash);
            const glowG=c.createRadialGradient(-.5,2.2,.2,-.5,2.2,2.2);
            glowG.addColorStop(0,spark+'cc');glowG.addColorStop(1,spark+'00');
            oval(-.5,2.0,2.1,1.3,glowG);
            oval(-1.55,-1.28,1.02,.96,'#fffdfa');
            oval(.45,1.5,.5,.44,'#fffdfa');
            c.restore();
            path('M-4.15 .5 Q-3.25 -4.65 2.75 -3.65 L5.15 -4.15 L4.0 -2.65 Q2.7 -3.45 -4.15 .5',lash);
            path('M-2.2 -3.9 Q0 -4.85 2.3 -4.05',null,'#b2776f52',.28);
            path('M-2.0 3.0 Q.5 3.3 2.4 2.4',null,'#a86e6844',.28);
          }else{
            // 正面/半侧裁剪式多层日系动画眼妆，去除硬边套圈。
            const eyeD='M-4.6 .15 Q-1.2 -5.6 4.1 -1.9 Q4.5 3.8 0 3.7 Q-4.1 3.7 -4.6 .15Z';
            path(eyeD,'#fffbf7');
            c.save();c.clip(new Path2D(eyeD));
            c.fillStyle=grad(-4.2,-.5,'#b89fb868','#c6b0c400');
            c.fillRect(-5.5,-6,11,5.5);
            c.save();c.translate(side?s*.42:0,0);
            oval(0,.2,3.55,3.32,grad(-3.1,3.55,lash,lash,colors[1],colors[2],spark));
            oval(0,-.25,1.76,2.06,lash);
            const crescent=c.createRadialGradient(0,2.1,.2,0,2.1,2.6);
            crescent.addColorStop(0,spark+'d8');crescent.addColorStop(1,spark+'00');
            oval(0,2.0,2.6,1.4,crescent);
            c.save();c.globalAlpha*=.32;
            oval(0,-1.7,2.1,.65,spark);
            c.restore();
            oval(-s*(side||1)*1.18,-1.32,1.06,.98,'#fffdfa');
            oval(1.62,1.52,.64,.5,'#fffdfa');
            oval(.25,2.65,.55,.24,'#fffdfab8');
            c.restore();
            c.restore();
            // 上粗下隐的羽翼睫毛 + 极细柔双眼皮 + 极淡外下缘提示。
            path('M-4.75 .4 Q-2.75 -5.2 3.35 -3.75 L5.25 -3.65 Q4.15 -2.55 3.88 -1.8 Q2.65 -4.65 -4.75 .4',lash);
            path('M-2.3 -4.2 Q0 -5.05 2.5 -4.25',null,'#b2776f52',.28);
            path('M-1.2 3.6 Q1.6 3.75 3.3 2.55',null,'#a86e6844',.28);
          }
          if(profile&&has('glasses')){
            oval(-.3,.25,3.0,3.5,'#f4eeff16',wear.rim||'#68547a',.48);
            path('M-2.1 -1.9 Q-1.5 -.1 -.9 1.0',null,'#ffffffaa',.38);
          }else if(has('glasses')){
            oval(0,.25,4.65,3.65,'#f4eeff16',wear.rim||'#68547a',.48);
            path('M-3.0 -2.0 Q-.7 -2.8 1.8 -2.3',null,'#fffafaaa',.36);
          }
          c.restore();
        }
        if(has('glasses'))path(profile?'M8.5 19.6 L0 20.8':`M${turn-1.6} 22.3 Q${turn} 21.6 ${turn+1.6} 22.3`,null,wear.rim||'#68547a',.46);
        if(side&&!profile)path(`M${turn+.25} 25.2 l.42 .38 -.58 .15`,null,'#cb8a7488',.26);
        c.save();c.translate(profile?12.2:turn,profile?25.8:27.6);
        if(profile){c.rotate(.08);c.scale(.68,.68);}
        path(expression==='smile'?'M-1.85 0 Q0 2.6 1.85 0':expression==='frown'?'M-1 1 Q0 -.85 1 1':'M-1.2 0 Q0 .5 1.2 0',null,'#a65b58',.52);
        c.restore();
      }
      // 发束从分缝向外铺开，侧面保留耳前的鬓发。
      const part=side?turn:silver?2:0;
      for(const s of [-1,1])mirror(s,()=>{
        const spread=back?0:part*s;
        if(short||profile&&s>0)return;
        const end=back?29:cut==='bob'?36:cut==='long'?40:27;
        if(side&&s>0&&!back)path('M3 -8 Q20 -5 19 15 Q18 19 20 22 Q15 20 14 15 Q5 6 3 -8',hair,deep);
        else path(`M${spread} -8 Q22 -7 19 15 Q18 22 21 ${end} Q13 ${end-4} 13 16 Q3 10 ${spread} -8`,hair,deep);
        if(back||profile&&s<0){
          path('M0 -8 C17 -7 19 9 12 23 Q9 28 1 30 Q6 23 2 13',hair);
          for(let i=0;i<3;i++)path(`M0 -8 Q${9+i*7} 3 ${i*5} 27`,null,mid,.39);
          return;
        }
        for(let i=2;i>=0;i--){
          const x=spread*(1-i*.22)+i*5,y=15+i;
          path(`M${spread} -8 Q${x+6} -4 ${x+4} 7 Q${x+4} 12 ${x+7} ${y} Q${x-2} 13 ${x-2} 4`,hair,deep,.33);
          path(`M${spread} -7 Q${x+3} -1 ${x+2} 7`,null,light,.48);
        }
      });
      if(side&&!back&&!profile){
        path('M-15 8 Q-8 12 -9 22 Q-10 18 -13 18 L-12 20 Q-17 17 -15 8',hair,mid,.36);
        path('M-11 13 Q-6 16 -7.8 24 Q-8 20 -11 18',hair,mid,.32);
      }
      if(back&&cut==='long'){
        path('M-16 11 C-19 35 4 37 -5 58 C6 55 6 44 10 36 Q17 24 17 10',grad(10,57,base,mid,base,light,mid));
        for(const s of [-1,1])mirror(s,()=>{
          path('M15 9 C22 29 -7 30 1 51 Q-5 43 1 32 C4 27 13 25 15 9',grad(9,51,base,light,base,mid),mid,.4);
          path('M13 12 C10 28 -4 22 2 45',null,light,.55);
        });
      }
      if(profile&&short){
        // 短发侧面：后脑勺/头顶/耳前羽毛状短碎发束，打破光滑圆头盔轮廓。
        path('M-17 7 C-20 18 -13 20 -17.8 24 Q-13.5 23 -12 20.6 Q-12 25 -8.8 27.2 L-9 24 Q-6 28.4 -3 29.2 L-4 26 Q-2 28.2 1 27.8 Q-3 25 -2 19 L5 9Z',grad(9,28,base,mid,deep),deep,.34);
        path('M-19.5 13 Q-22.2 16.5 -19.2 19.8 Q-20.8 17 -18.2 15.2Z',mid,deep,.24);
        path('M-12 16 Q-10 21 -7 22 M-6 19 Q-6 23 -3 25',null,base,.34);
        path('M4 -8 C13 -6 15 2 16.2 8 Q17 12.2 18.8 13.8 Q14.4 13 12 8 Q13 12 11.8 15.2 Q10 12 7 10 L3 1',hair,deep,.36);
        path('M1 -8 C-11 -8 -18 1 -19.5 10 Q-19.8 14 -21.8 16.5 Q-17.2 15.2 -14.8 11 Q-16 17 -19.8 20 Q-12.5 20.2 -8 15 Q-9 18 -12 20 Q-5 20 -1 16 L5 10 L5 -5',hair,deep,.32);
        path('M6 6 Q4 13 2 17 C1.4 19 2.3 22 4.7 23.5 Q3.7 20 5.5 18 Q8 15 9 10',hair,mid,.32);
        path('M3 -8 C13 -3 10 10 5.7 16 Q6.6 13 6 10 Q4 16 -5.5 18 Q-3 16 -2.4 14.6 Q-7 17 -13 15.5 C-4 14 0 7 -2 0',hair,deep,.32);
        path('M2 -7 C6 1 2 11 -9 13 Q0 9 -1 1',hair,mid,.32);
        tuft([3,-8],[-7,-6],[-7,10],[-17.8,12],[-1,3],[-6,13]);
        tuft([3,-8],[13,3],[5,15],[-8,17],[4,1],[4,10]);
        tuft([4,-8],[14,-4],[12,9],[17.8,13.5],[7,-3],[8,11]);
        tuft([-4,-6],[-16,-1],[-18,7],[-21.5,11.5],[-11,0],[-14,7],false);
        hairStrands(3,-7.2,[[-8,-4,-16,6],[-3,-1,-14,14],[4,0,2,18],[9,-2,12,11],[12,-1,15,9]],deep,.34,.24);
        path('M-11 10 Q-5 7 -4 1 M-6 14 Q3 11 4 4 M9 4 Q9 10 7 13',null,base,.34);
      }else if(profile){
        // 正侧面发冠：放射发流 + 侧前轻盈刘海 + 贴颊尖梢鬓发 + 后脑勺蓬松起伏。
        path('M5 -8 C16 -4 17.5 6 18.6 14.2 Q15.4 13.2 12.2 8 Q13.2 12 11.2 15.2 Q8 11 6 6',hair,silver?deep:mid,.34);
        path('M6 -7 C15 3 6.2 13 5.2 18 Q4.2 16 5.1 12 Q2.2 20 -10.5 20.5 Q-6 19 -5 16 Q-11.5 19.5 -18.2 16.5 Q-16 6 -12.5 2',hair,deep,.34);
        path('M4 -6 Q10.2 1 6 9.2 Q3 16 -8.5 17.5 Q5 13 4 -6',hair,silver?deep:mid,.3);
        path('M8 5 Q7.2 12 5.2 16.5 Q3 19.8 5.2 24.2 Q2 22.8 2.4 18 Q3 15 8 5',hair,silver?deep:mid,.28);
        path('M-19 10 Q-21.5 14 -18.8 18.5 Q-19.5 14 -16.8 12Z',mid,deep,.22);
        hairStrands(3,-7.2,[
          [-8,-4,-18,7],[-4,-2,-17,15],[0,0,-12,20],[5,-1,1,21],
          [9,-2,8,16],[12,-1,14,12],[14,1,17,11]
        ],silver?deep:mid,silver?.44:.32,.26);
        hairStrands(3,-7.0,[[-5,-3,-12,6],[6,-1,9,10],[10,0,12,8]],light,.44,.22);
        if(cut==='twin'){
          // 正侧面细巧深紫发箍分线弧。
          path('M2.2 -7.4 Q-1.2 4 1.5 16.5',null,deep,1.05);
          path('M2.6 -7.2 Q-.7 4 1.9 16.2',null,light,.36);
        }
        if(cut!=='twin'&&cut!=='pony'){
          path('M-2 16 Q-6 25 1 30 Q-6 28 -8 23 Q-9 30 -15.5 33.5 Q-12.5 23 -16.5 13',hair,silver?deep:mid,.36);
          path('M5 14 C1 24 10 30 5 36 C7 28 -1 23 5 14',grad(14,36,base,mid,light,base),silver?deep:mid,.32);
        }
      }
      if(short&&back){
        path('M-18 11 Q-19 20 -14 24 L-14 22 Q-11 27 -6 28 L-7 25 Q-4 30 0 30 Q7 30 10 25 L9 28 Q17 24 18 10',grad(10,31,base,mid,deep),deep,.38);
        for(const s of [-1,1])mirror(s,()=>{
          tuft([14,10],[21,19],[13,26],[8,29],[15,19],[10,23],false);
          tuft([5,3],[17,11],[11,25],[s>0?1:4,s>0?30.8:29.6],[6,11],[1,23],false);
          tuft([0,-8],[15,-8],[19,8],[7,24],[4,1],[10,11]);
        });
        tuft([0,-8],[-10,-2],[-7,15],[3,22],[9,-3],[2,12]);
      }
      if(short&&back&&side){
        path('M14 18 Q19 17 17 22 Q16 24 14 24Z',skin,'#b3675d');
        path('M11 6 Q16 14 13 23 Q10 27 7 27 Q11 24 10 19',hair,deep,.35);
      }else if(back&&side){
        path('M16 18 Q20 19 16 24 Q14 26 12 26Z',skin,'#b3675d');
        path('M9 -6 Q20 5 13 22 L13 17 Q9 28 1 30 Q10 14 9 -6',hair,deep,.36);
      }
      if(!back&&!profile&&cut==='bob'){
        path('M-11 3 Q-13 13 -8 16 L-4 15 L-3 17 L3 16 L5 13 L7 15 L10 14 L9 3',hair,mid,.38);
      }
      if(short&&!back&&!profile){
        // 羽毛状鬓发与 M 形微凌乱层次刘海。
        for(const s of [-1,1])mirror(s,()=>{
          if(side&&s<0){
            tuft([15,7],[20.5,18],[17.2,23],[14,26.2],[13,13],[12,18],false);
          }else{
            tuft([13,4],[21.5,12],[15.2,20],[18.6,22.2],[11,12],[15,19],false);
            tuft([12,4],[16.2,8],[18.2,17],[13.8,22.5],[10,9],[12,16]);
          }
        });
        c.save();c.translate(side?1.6:0,0);
        path('M-13.5 6 L12.5 6 L14.5 18 Q9 16.5 6 12.5 L5.5 17.5 Q1 13.5 -1 17 L-3.5 12.5 Q-7 17 -14 18Z','#993c2d22');
        tuft([-2,-8],[-13.5,-6.5],[-12.2,11],[-16.5,18.2],[-6,-5],[-3,9]);
        tuft([-1,-8],[12.5,-7.5],[11.2,9],[15.8,16.5],[1,0],[5,14]);
        tuft([-2,-8],[-1,-1],[.5,13],[-11.2,17.0],[-10.5,-2],[-5.8,10]);
        tuft([-1,-8],[6.2,-3.5],[4.2,8],[10.4,16.8],[-2.8,-1],[1.2,14]);
        tuft([-2,-8],[-6.8,-1.5],[-4.8,12],[1.2,18.6],[2.2,-1],[-1.6,8]);
        tuft([-.5,-8],[1.2,-2],[3.5,9],[5.6,15.8],[6.2,-2],[4.8,9]);
        hairStrands(-1,-7.2,[[-10,-3,-14,10],[-4,-1,-7,13],[3,-1,7,13],[9,-3,13,9]],deep,.3,.22);
        c.restore();
      }else if(!back&&!profile){
        // 三位女生专属分层 sculpted 刘海：3~4 大股柔和长弧 + 中央不等长轻盈 V 尖梢。
        c.save();c.translate(side?1.8:0,0);
        const p=silver?.8:cut==='twin'?0:-1.2;
        const gEdge=silver?deep:mid;
        path('M-15.5 6 L15.5 6 L15.8 18 Q10 15.5 6.8 13 L3.2 17.5 Q0 14 -3.5 17.8 L-7 13 Q-10.5 15.5 -15.2 18Z','#a0564b17');
        // 左右外侧包颊长弧鬓发大片。
        const sideL=grad(-7,24,mid,base,light,mid);
        path(`M${p} -7.6 C${p-8} -7.2 -15.8 -2.5 -17.2 10.5 Q-17.8 18.5 -13.6 24.0 Q-13.2 17 -10.8 14.8 Q-10 18.5 -7.8 18.8 Q-7.2 11.5 -3.6 8.2 Q-.8 6 ${p} -7.6Z`,sideL,gEdge,.2);
        path(`M${p} -7.6 C${p+8} -7.2 15.8 -2.5 17.2 10.5 Q17.8 18.5 13.6 24.0 Q13.2 17 10.8 14.8 Q10 18.5 7.8 18.8 Q7.2 11.5 3.6 8.2 Q.8 6 ${p} -7.6Z`,sideL,gEdge,.2);
        // 三大股柔和长弧主体 + 不等长轻盈 V 尖碎发。
        const mainL=grad(-7,19,mid,light,base,mid+'dd');
        if(cut==='twin'){
          path(`M${p-.5} -7.6 C${p-6.8} -4.5 ${p-10.2} 6 ${p-10.8} 17.8 Q${p-7.2} 14.2 ${p-5.8} 10.2 Q${p-4.2} 14.5 ${p-3.2} 18.8 Q${p-.8} 13.2 ${p+.4} 5Z`,mainL,gEdge,.18);
          path(`M${p+.5} -7.6 C${p+6.8} -4.5 ${p+10.2} 6 ${p+11.2} 17.6 Q${p+7.6} 13.8 ${p+6.0} 10.0 Q${p+4.2} 14.8 ${p+2.8} 18.6 Q${p+.8} 13.0 ${p-.2} 5Z`,mainL,gEdge,.18);
          path(`M${p-1.4} -7.2 C${p-2.8} 1 ${p-2.2} 10 ${p-.6} 16.8 Q${p+1.2} 13.5 ${p+1.8} 8.5 Q${p+3.2} 13.8 ${p+4.6} 17.2 Q${p+3.6} 8 ${p+1.4} -7.2Z`,mainL,gEdge,.16);
        }else if(silver){
          // 轻柔微偏右分缝，发梢自然拂过紫灰细框眼镜上沿。
          path(`M${p-.4} -7.6 C${p-7.2} -4.2 ${p-10.4} 6.5 ${p-10.6} 18.4 Q${p-7.0} 14.6 ${p-5.2} 10.4 Q${p-3.2} 14.8 ${p-2.2} 18.2 Q${p-.4} 12.2 ${p+.4} 4Z`,mainL,gEdge,.2);
          path(`M${p+.4} -7.6 C${p+6.2} -4.2 ${p+9.6} 6.2 ${p+10.4} 18.0 Q${p+6.8} 14.0 ${p+5.0} 10.2 Q${p+3.2} 14.6 ${p+2.2} 18.0 Q${p+.6} 12.0 ${p-.2} 4Z`,mainL,gEdge,.2);
          path(`M${p-.8} -7.2 C${p-1.8} 2 ${p-1.4} 10 ${p+.2} 16.2 Q${p+2.0} 13.0 ${p+1.6} -7.2Z`,mainL,gEdge,.18);
        }else{
          // 微偏左分缝，两股八字长弧 + 中央轻盈 V 尖碎发。
          path(`M${p-.2} -7.6 C${p-6.2} -4.5 ${p-9.6} 6 ${p-10.2} 18.0 Q${p-6.6} 14.2 ${p-4.8} 10.0 Q${p-2.6} 14.6 ${p-1.8} 17.8 Q${p-.2} 12.2 ${p+.4} 4Z`,mainL,gEdge,.18);
          path(`M${p+.6} -7.6 C${p+7.8} -4.2 ${p+11.2} 6.5 ${p+11.8} 18.4 Q${p+8.2} 14.2 ${p+6.2} 10.2 Q${p+4.2} 15.0 ${p+3.0} 18.6 Q${p+1.2} 12.6 ${p} 4Z`,mainL,gEdge,.18);
          path(`M${p-.5} -7.2 C${p-1.2} 1.5 ${p-.2} 10 ${p+1.4} 16.6 Q${p+2.8} 13.2 ${p+3.6} 8.6 Q${p+4.6} 13.0 ${p+5.4} 16.4 Q${p+4.4} 8 ${p+2.0} -7.2Z`,mainL,gEdge,.16);
        }
        hairStrands(p,-7.4,[
          [p-10,-2,p-14,12],[p-6,-1,p-8,13],[p-2,0,p-3,12],
          [p+2,0,p+3,12],[p+6,-1,p+8,13],[p+10,-2,p+14,12]
        ],gEdge,silver?.44:.28,.22);
        // 外缘飘逸细碎发丝。
        path(`M${p-15.5} 12 Q${p-17.2} 18 ${p-15.4} 22.6 M${p+15.5} 12 Q${p+17.2} 18 ${p+15.4} 22.6`,null,gEdge,.24);
        c.restore();
      }
      // 经典日系透眉画法：在刘海上方以半透明柔色轻描两道眉毛，自然显露神态。
      if(!back){
        c.save();c.globalAlpha*=.62;
        for(const s of profile?[-1]:[-1,1]){
          const far=side&&s===1,x=profile?10.0:turn+s*span*(far?.82:1);
          c.save();c.translate(x,(profile?21.1:22.1)-5.0*rise);
          c.scale(s*(profile?.74:far?.74:1),1);
          path(expression==='frown'?'M-2.8 .8 Q0 -.6 2.8 -.8':'M-2.9 .1 Q0 -.95 2.9 -.1',null,deep,.36);
          c.restore();
        }
        c.restore();
      }
      if(short&&!profile){
        for(const s of [-1,1])mirror(s,()=>{
          tuft([0,-8],[14,-10],[14,8],[21,9],[9,-4],[9,12]);
          tuft([3,-7],[15,-4],[12,9],[19,14],[9,0],[6,11]);
          path('M11 2 Q12 13 19 15 M8 -6 Q16 -3 18 5',null,mid,.29);
          if(!back||s<0){
            tuft([16,10],[21,15],[16,20],[20,22],[15,12],[13,20],false);
            path('M18 16 Q18 20 21 21 M17 19 Q15 23 17 25',null,mid,.29);
          }
        });
      }
      // 反光随发束弯曲，侧面沿耳后方向收拢。
      if(short){
        // 发顶反光沿各束弧面断开，发梢保留透出的底色。
        for(const s of [-1,1])mirror(s,()=>{
          const root=(profile?3:side&&!back?0:-2)*s;
          for(const [x,y,w] of [[1.6,-.4,1.2],[5.6,.35,2.25],[10,1.65,1.5],[13.7,3.8,.68]]){
            c.save();c.globalAlpha*=.55;
            path(`M${root} -8 Q${x-.6} -6 ${x+1} ${y+4}`,null,light,.23);
            c.translate(x,y+.44*Math.sin(x*s));c.rotate(-.05*x);c.scale(w,.56+.3*Math.cos(x+s));
            path('M-1 -1.3 Q-.55 -.46 -.27 -.7 L.1 -1.4 L.24 -.4 L.89 -.5 L.68 1.3 L.25 .58 L-.21 1.7Z',shine);
            path('M1.18 -.6 L1.44 .65 L1.1 .2Z',light);
            c.restore();
          }
        });
      }else{
        // 放射状发丝沟槽 + 沿发流断开的纤细竖弧天使光丝。
        const gx=silver?.8:cut==='twin'?0:-.8;
        if(!profile)hairStrands(gx,-7.4,[
          [-10,-5,-16,5],[-14,-1,-19,14],[-6,-3,-10,9],[-2,-1,-3,8],
          [2,-1,3,8],[6,-3,10,9],[10,-5,16,5],[14,-1,19,14]
        ],silver?deep:mid,silver?.44:.28,.24);
        for(const s of [-1,1])mirror(s,()=>{
          if(profile&&s>0)return;
          const spots=profile?[[-10.2,1.8,2.8],[-4.8,1.2,3.4],[1.4,1.6,2.8],[7.6,3.0,2.2]]:
            [[2.2,1.2,2.0],[6.4,1.6,2.8],[10.6,2.6,2.1],[14.2,4.4,1.3]];
          for(const [x,y,h] of spots){
            c.save();c.globalAlpha*=profile?.72:.62;
            path(`M${x-.85} ${y} Q${x} ${y+h*.5} ${x+.95} ${y+h} Q${x+.2} ${y+h*.4} ${x+.6} ${y-.2}Z`,shine);
            c.restore();
          }
          if(!profile)path('M9 -6 Q17 -3 18 9 M16 4 Q21 14 17 20',null,silver?deep:base,.26);
        });
      }
      if(short){
        // 纤细飘逸的弧形短发呆毛（远离顶边安全区）。
        path('M0 -7.6 C2.6 -13.4 8.8 -13.2 11.4 -9.6 C7.8 -11.8 3.2 -10.6 .6 -7.4Z',mid,deep,.24);
        path('M-.2 -7.6 C-3.2 -13.6 -9.8 -12.8 -12.6 -8.4 C-8.8 -11.0 -3.8 -10.4 -.8 -7.4Z',mid,deep,.24);
        if(!profile)for(const s of [-1,1])mirror(s,()=>{
          path('M4 -8 Q13 -8 17 2 M13 -2 Q17 10 21 10',null,mid,.26);
        });
      }
      if(twin&&back){
        // 双丸子头背面增加可爱折线分缝。
        path('M0 -7 L-1.4 -2 L1.4 3 L-1.4 9 L1.4 15 L-.7 22 L0 29',null,deep,.42);
        path('M-.3 -6 L-1.7 -1.8 L1.1 3 L-1.7 9 L1.1 15 L-1.0 22',null,light,.24);
      }
      if(twin){
        // 纤细轻盈双呆毛（远离顶边安全区）。
        path('M0 -7.6 C-2.5 -11.4 -7.2 -12.8 -10.8 -9.6 C-6.8 -11.6 -2.8 -10.2 -.5 -7.4Z',mid,deep,.26);
        path('M0 -7.6 C2 -11.2 6.4 -12.2 9.4 -9.4 C5.8 -10.8 2.4 -9.6 .5 -7.4Z',mid,deep,.26);
      }
      if(cut==='twin'||cut==='pony'&&(side||back))for(const s of cut==='pony'||profile?[-1]:[-1,1]){
        const x=cut==='pony'?(side?-15:0):profile?-16.5:s*16.8-turn*.72;
        const by=cut==='twin'?.8:5;
        const rx=cut==='twin'?6.6:6.2,ry=cut==='twin'?6.3:6.0;
        // 螺旋缠绕发纹的双丸子头，消除塑料圆球感与大块白斑。
        path(`M${x} ${by-ry} C${x+rx*.78} ${by-ry*.98} ${x+rx*1.04} ${by-ry*.18} ${x+rx*.95} ${by+ry*.36} Q${x+rx*.84} ${by+ry*.94} ${x+rx*.14} ${by+ry*1.02} Q${x-rx*.66} ${by+ry*1.02} ${x-rx*.95} ${by+ry*.36} C${x-rx*1.04} ${by-ry*.18} ${x-rx*.78} ${by-ry*.98} ${x} ${by-ry}Z`,grad(by-ry,by+ry,light,base,mid,deep),deep,.4);
        path(`M${x-rx*.74} ${by+.8} C${x-rx*.55} ${by+ry*.85} ${x+rx*.65} ${by+ry*.75} ${x+rx*.7} ${by-.2} C${x+rx*.72} ${by-ry*.85} ${x-rx*.52} ${by-ry*.75} ${x-rx*.44} ${by+.2} C${x-rx*.35} ${by+ry*.55} ${x+rx*.35} ${by+ry*.4} ${x+rx*.3} ${by-.3}`,null,deep,.36);
        path(`M${x-rx*.52} ${by-ry*.52} Q${x} ${by-ry*.86} ${x+rx*.5} ${by-ry*.48} M${x-rx*.62} ${by+ry*.38} Q${x} ${by+ry*.72} ${x+rx*.58} ${by+ry*.28}`,null,mid,.32);
        c.save();c.globalAlpha*=.62;
        path(`M${x-rx*.46} ${by-ry*.38} Q${x-rx*.12} ${by-ry*.62} ${x+rx*.18} ${by-ry*.55}`,null,shine,.78);
        path(`M${x+rx*.28} ${by-ry*.28} Q${x+rx*.48} ${by-.08} ${x+rx*.46} ${by+ry*.16}`,null,shine,.58);
        c.restore();
      }
      c.restore();
      if(!has('hairpin')||dir==='e'){c.restore();return null;}
      const x=(back?-1:1)*(profile?3:back&&side?14+side*5:side===1?17:14),y=twin?3.5:4;
      c.save();c.translate(x,y);
      if(model==='user')oval(0,0,3.5,2.2,wear.pinColor||gold,edge);
      else if(silver){
        // 交织三环凯尔特结形发饰
        for(const a of [-.65,0,.65]){
          c.save();c.rotate(a);
          oval(0,0,4.2,1.9,null,deep,1.55);
          oval(0,0,4.2,1.9,null,wear.pinColor||'#f5f2ff',.92);
          c.restore();
        }
      }else if(twin)path('M0 -5.2 L1.35 -1.35 L5.2 0 L1.35 1.35 L0 5.2 L-1.35 1.35 L-5.2 0 L-1.35 -1.35Z',wear.pinColor||'#fffdfa',deep,.62);
      else{
        path('M0 3.6 L-5.4 1.8 L-5.2 6.8 L-1.2 4.8 L-3.4 14.5 L-.2 12.6 L1 5.6 L4.2 14.5 L6.2 13.5 L2.2 4.8 L5.2 6.8 L5.4 1.8Z','#322430',ink,.42);
        for(let i=0;i<5;i++){c.rotate(Math.PI*.4);oval(0,-2.45,1.95,2.2,wear.pinColor||'#ffbe42','#d87a24',.45);}
        oval(0,0,1.45,1.45,'#fff2a8','#d87a24',.35);
      }
      c.restore();c.restore();return [x*1.13,y+2.2];
    }
    function clothes(rig,model){
      const {side,profile,back,limbs,bob,far,swing}=rig;
      const user=model==='user',coat=has(user?'forest_cardigan':'cardigan');
      const [seam,cloth,glow]=wear.knit;
      const knit=twin&&coat?grad(34,58,'#a6d6ff','#83a8ec','#9c78cc'):grad(34,58,glow,cloth,cloth,seam);
      const [shade,pleat,ridge]=wear.skirt;
      const w=profile?5.8:side?7.6:user?8.2:8.0,center=side*(profile?4.2:2.8);
      const stroke=(d,color,width)=>path(d,null,color,width);
      // 在裁片内画低对比的针路，沿肩、肘和袖口弯折。
      function fabric(panel,a,b,end,width){
        paint(panel,knit,seam,.48);
        if(!coat||twin)return;
        c.save();c.clip(panel);
        const stitches=new Path2D();
        for(let j=-width;j<=width;j+=1.22){
          stitches.moveTo(a[0]+j,a[1]);
          stitches.quadraticCurveTo(b[0]+j*1.15,b[1],end[0]+j,end[1]);
        }
        c.globalAlpha*=.36;
        c.setLineDash([.68,.45]);
        paint(stitches,null,glow,.32);
        c.translate(.43,.18);paint(stitches,null,seam,.22);
        c.restore();
      }
      // 用同一条曲线包住关节，宽度沿肢段法线变化，保留原来的掌心和落脚点。
      function tapered(a,b,start,end,fill,edgeColor,joint=null){
        const pivot=joint||lerp(a,b,.5);
        const normal=(u,v)=>{
          const n=Math.hypot(v[0]-u[0],v[1]-u[1])||1;
          return [(v[1]-u[1])/n,(u[0]-v[0])/n];
        };
        const offset=(p,n,w)=>[p[0]+w*n[0],p[1]+w*n[1]];
        const n1=normal(a,pivot),n2=normal(pivot,b),n=normal(a,b);
        const contour=(s,inset=0)=>{
          const width=(start+end)*.5-inset;
          const top=offset(a,n1,(start-inset)*s),bottom=offset(b,n2,(end-inset)*s);
          const mid=offset(pivot,n,width*s);
          const upper=offset(lerp(a,pivot,.76),n1,(width+.53)*s);
          const lower=offset(lerp(pivot,b,.47),n2,(width+.48)*s);
          return {top,bottom,mid,upper,lower};
        };
        const l=contour(-1),r=contour(1);
        const cap=offset(a,[-n1[1],n1[0]],joint||start>=4 ? -1.75*start:.45);
        const hem=offset(b,[-n2[1],n2[0]],1.6);
        path(`M${l.top} Q${cap} ${r.top} Q${r.upper} ${r.mid} Q${r.lower} ${r.bottom} Q${hem} ${l.bottom} Q${l.lower} ${l.mid} Q${l.upper} ${l.top}Z`,fill,edgeColor,.44);
        const h=contour(-1,.88);
        path(`M${h.top} Q${h.upper} ${h.mid} Q${h.lower} ${h.bottom}`,null,'#fff9ed42',.62);
      }
      function leg({hip,knee,ankle,toe:[x,y],s}){
        const tights=has('tights'),socked=has('socks')&&!user;
        const tone=user?pleat:tights?wear.sock:skin;
        const line=user?shade:tights?ink:'#be8374';
        let fill=tone;
        if(user){
          fill=c.createLinearGradient(knee[0]-5,knee[1],knee[0]+5,knee[1]+hip[0]*.17);
          fill.addColorStop(0,shade);fill.addColorStop(.16,pleat);
          fill.addColorStop(.58,pleat);fill.addColorStop(1,shade);
        }
        tapered(hip,ankle,user?3.8:3.2,user?3.2:2.0,fill,line,knee);
        if(user){
          const [u,v]=knee,[a,b]=ankle;
          c.save();c.translate(u,v);c.scale(s,1);
          path('M-3.2 -2.6 Q-.8 -.2 2.4 -1 L-1.6 .4 Q-.2 1.4 1.6 1.5 Q-1.6 1.8 -3.2 .4Z',shade+'a6');
          stroke('M-2.7 -1.7 Q-.2 -.1 2.1 -1',ridge,.4);
          path('M-2.4 -1.6 Q-1.6 -8 -2 -11 Q.2 -8 -.3 -2.4Z',ridge+'38');
          c.restore();
          c.save();c.translate(a,b);
          path('M-3.2 -4.5 Q-1.6 -2.6 3 -3.5 L.8 -2 L-3.2 -1Z',shade+'88');
          path('M-3.3 -2.6 Q0 -1.7 3.3 -2.6 L3.25 .4 Q0 1.1 -3.25 .4Z',grad(-3,1,pleat,ridge,pleat),shade,.42);
          stroke('M-2.8 -.5 Q0 .2 2.8 -.5',shade,.28);c.restore();
        }
        if(socked){
          const top=lerp(knee,ankle,.38);
          tapered(top,ankle,2.7,2.2,wear.sock,'#b0b4c4');
          path(`M${top[0]-2.7} ${top[1]-.4} q2.7 1.1 5.4 0`,null,'#c4c8d6',.48);
          if(!twin)stroke(`M${top[0]-2.4} ${top[1]+1.5} q2.4 .8 4.8 0`,'#aeaff0',.56);
        }
        if(!has('shoes')&&!has('sneakers')){oval(x,y,2.8,2.2,skin,ink);return;}
        c.save();c.translate(x,y);c.scale(side||s,1);
        const [dark,,lit]=ramp(wear.shoe),sport=has('sneakers');
        const upper=grad(-5,3,lit,wear.shoe,dark);
        // 足尖轻收贴合 Q 版比例，鞋底仍稳稳覆盖落脚点。
        if(!back){
          c.translate(0,.25);c.scale(profile?.98:side?.88:.84,profile?.98:1.05);
          c.rotate(profile?.02:side?.04:.05);
        }else{
          c.translate(0,.35);c.scale(.88,.98);
        }
        // 鞋跟与鞋头共享落脚点，鞋面随视角缩短。
        const sole=sport?'#fffdf6':'#291e29';
        const shoe=profile?'M-4.3 -4.4 Q-1 -3.3 .7 -4.45 C2 -1.4 6.8 -2.5 6.45 .75 Q6.25 2.1 1 1.8 L-4.2 1.55Z':
          'M-4.05 -4 Q-.4 -5.2 2.55 -4 C3.2 -2 6.25 -2.08 5.8 .9 Q5.2 2.9 -2.35 2.15 Q-5 1.95 -4.05 -4Z';
        path(shoe,upper,ink,.45);
        stroke(profile?'M-4 1.6 H-.8 Q5 2.42 6.16 1':'M-3.86 1.3 Q.35 3.18 5.5 1.28',sole,sport?1.75:.97);
        if(!sport&&profile)path('M-4 1.4 L-.95 1.8 V2.68 H-4Z',sole);
        if(back){
          stroke('M-1 -3.5 L-1 1 M-3 -.7 Q0 .3 3 -.65',lit,.43);
        }else if(sport){
          path('M1.4 .55 Q3.4 -2.4 5.7 -.2 L5.7 1 Q3 2 1.4 .55','#fdfaff');
          stroke('M-2 -3.8 l3 .45 -2 1 3 .47','#fff',.61);
          stroke('M-3.9 -.7 Q-1 .35 1.7 .33',lit,.48);
        }else{
          if(user){
            path('M-3.1 -2.8 Q-.1 -3.5 2.5 -2.75 L3.15 -1.27 Q0 -2 -3.1 -1.35Z',wear.shoe,lit,.31);
            stroke('M-.85 -2.3 h1.64',dark,.53);
          }else{
            oval(.25,-2.85,2.65,1.49,tone);
            stroke('M-2.38 -2.6 Q0 -3.5 2.75 -2',wear.shoe,1);
            oval(-2.2,-2.7,.5,.48,gold);
          }
          stroke('M-2.9 -.65 Q-.55 1.9 4.7 .18',lit,.33);
          oval(2.75,-.53,1.17,.33,'#ffeed4b5');
        }
        c.restore();
      }
      // 以肩线、肘尖和袖口两端围出整片衣袖。屈肘时外侧绕过肘尖，内侧在肘窝收拢。
      function sleeve(shoulder,elbow,wrist,s,bent){
        const [sx,sy]=shoulder,[ex,ey]=elbow,[wx,wy]=wrist;
        const dx=wx-ex,dy=wy-ey,len=Math.hypot(dx,dy)||1;
        const nx=s*dy/len,ny=-s*dx/len;
        const cuff=k=>[wx+k*nx,wy+k*ny];
        const root=[sx-2.8*s,sy-1.6],outer=[sx+3.3*s,sy+3.0];
        const d=new Path2D();
        d.moveTo(...root);
        d.bezierCurveTo(sx-.2*s,sy-2.6,sx+2.8*s,sy-2.1,...outer);
        d.quadraticCurveTo(ex+3.9*s,ey-1.8,ex+3.4*s,ey);
        if(bent){
          d.bezierCurveTo(ex+3.0*s,ey+4.8,ex+nx*3.2,ey+ny*3.5,...cuff(2.6));
          d.lineTo(...cuff(-2.6));
          d.quadraticCurveTo(ex-3.0*s,ey-3.2,ex-3.0*s,ey-2.8);
        }else{
          d.bezierCurveTo(ex+dx*.38+nx*4.1,ey+dy*.38+ny*4.1,
            wx-1.6*dx/len+nx*3.8,wy-1.6*dy/len+ny*3.8,...cuff(2.6));
          d.lineTo(...cuff(-2.6));
          d.quadraticCurveTo(ex+dx*.45-nx*3.1,ey+dy*.45-ny*3.1,ex-2.9*s,ey);
        }
        d.bezierCurveTo(sx-2.4*s,sy+4.8,sx-2.2*s,sy+1.6,...root);
        d.closePath();
        fabric(d,[sx,sy-3.5],[ex,ey],[wx,wy],3.8);
        c.save();c.clip(d);
        path(`M${root} Q${sx+1.6*s} ${sy-3.2} ${outer} Q${sx+s} ${sy-1} ${root}`,'#fff5e548');
        const fold=c.createLinearGradient(sx-3*s,sy,sx+s,sy);
        fold.addColorStop(0,seam+'69');fold.addColorStop(1,seam+'00');
        path(`M${sx-3*s} ${sy} Q${sx+s} ${sy+4.8} ${ex} ${ey-1.6} Q${ex-2.4*s} ${ey} ${ex-4.6*s} ${ey+1}Z`,fold);
        if(bent){
          path(`M${ex-3*s} ${ey-3} q${s*3} -.8 ${s*4.8} .8 q${-s*2.4} -.5 ${-s*4} .8Z`,seam+'99');
          stroke(`M${ex+1.5*s} ${ey} Q${ex} ${ey+1.8} ${cuff(1.4)}`,glow,.48);
        }else{
          path(`M${wx+3*s} ${wy-3.2} q${-.8*s} 1.6 ${-3.8*s} 1.7 q${s*3} .4 ${3.8*s} -.6Z`,seam+'66');
          stroke(`M${sx+1.4*s} ${sy+1.8} Q${sx+1.9*s} ${sy+5} ${ex+1.7*s} ${ey-.8}`,glow,.4);
        }
        c.restore();
      }
      function arm({shoulder,elbow,palm,hand,s}){
        const [x,y]=palm,wrist=lerp(palm,elbow,Math.min(.48,3.2/Math.max(1,Math.hypot(x-elbow[0],y-elbow[1]))));
        const axis=Math.atan2(elbow[0]-x,y-elbow[1]);
        c.save();c.translate(x,y);c.rotate(axis);c.scale(s*.94,.92);
        if(rig.grip===hand){
          path('M-2.1 -4 L2 -4 Q3 -2 2.8 0 Q2.8 2 1.4 2.4 L-1.4 2 Q-3 1.8 -2.7 -.4 L-3 -1.8 Q-2.5 -2.6 -1 -1.2 L.3 -.3 Q.8 -1.6 -2.1 -4Z',grad(-3,2,skin,'#ffc7a2'),'#995849',.46);
          path('M-2 -1 L-.5 .1 M-.9 1.8 L-.6 1 M.45 2 L.7 1',null,'#cd876e',.38);
        }else{
          path('M-2 -4 L2 -4 Q3 1 1.7 2.5 Q.2 3.7 -1.6 2.2 Q-2.1 2 -2.1 .8 Q-3.4 .6 -2.6 -.7Z',grad(-3,3,'#e5a68c',skin,'#ffdcc8'),'#ad645b',.42);
          path('M-2 .9 Q-.9 1 -1 -.5 M0 2.6 L-.2 1.5 M1 2.6 L.9 1.4',null,'#cf8e80',.33);
        }
        c.restore();
        if(!coat&&has('tee')){
          tapered(elbow,wrist,2.2,1.8,skin,'#ba7260');
          tapered(shoulder,elbow,3.4,3.1,knit,seam);
        }else{
          const bent=rig.grip===hand;
          sleeve(shoulder,elbow,wrist,s,bent);
          c.save();c.translate(x,y);c.rotate(axis);
          if(!bent){
            path('M-3.0 -9 Q-1.6 -6.5 1.6 -7.2 L-1.6 -5.5 L.8 -5.7 L-2.4 -4.2Z',seam+'87');
            path('M-2.7 -6.5 Q-1.6 -4.6 1.6 -5.5 M-2.4 -9 L-.3 -7.8',null,glow,.48);
          }
          path('M-2.8 -5.1 Q0 -4.3 2.8 -5.1 L2.5 -2 Q0 -1.2 -2.5 -2Z',grad(-5.1,-1.5,seam,cloth,cloth),seam,.42);
          for(let j=-1.8;j<2.2;j+=1.2)stroke(`M${j} -4.3 v2.1`,glow,.32);
          c.restore();
        }
        if(hand==='left'&&(has('watch')||has('bracelet'))){
          c.save();c.translate(x,y);c.rotate(axis);
          if(rig.grip===hand)c.translate(0,-1.5);
          stroke('M-2.1 -1 h4.2',twin?wear.watch:'#784530',1.15);
          const radius=twin ? .72:1.2;
          oval(0,-1,radius,radius,'#fffae5',wear.watch,.6);
          if(!twin)stroke('M0 -1.8 v.8 l.7 .4',ink,.3);
          c.restore();
        }
      }
      // 正面包在本人左侧时，从右面看只能露出包底和后缘。
      const farBag=profile&&side===(silver||model==='claudia'?-1:1);
      if(farBag&&has('bag')){c.save();c.translate(0,bob);satchel();c.restore();}
      leg(limbs[far]);leg(limbs[-far]);
      if(side)arm(limbs[far]);
      c.save();c.translate(0,bob);
      if(has('skirt')){
        const h=silver?83:twin?70:75,r=profile?10.5:13.5;
        const flare=r+Math.abs(swing)*.38;
        const outline=new Path2D(`M-7.5 52 H7.5 Q${r-1.8} ${h-5} ${flare+swing} ${h-2} q${-flare} 4 ${-2*flare} 0 Q${-r+1.8} ${h-5} -7.5 52Z`);
        paint(outline,pleat,ink,.7);c.save();c.clip(outline);
        for(let i=-5;i<5;i++){
          const x=i*flare/5+swing,span=flare/5;
          const g=c.createLinearGradient(x,h,x+span,h-span*(x-i*1.5)/(h-52));
          [shade,pleat,ridge,pleat].forEach((v,k)=>g.addColorStop([0,.38,.8,1][k],v));
          const fold=(i*1.5+x)*.5-swing*.4,step=(1.5+span)*.5;
          path(`M${i*1.5} 52 h1.5 Q${fold+step} ${(h+52)/2} ${x+span} ${h} H${x} Q${fold} ${(h+52)/2} ${i*1.5} 52Z`,g,shade,.2);
          if(model==='claudia')stroke(`M${i*1.5} 52 Q${fold} ${(h+52)/2} ${x} ${h}`,'#fff1c7ac',.44);
        }
        if(model==='claudia')for(let y=58;y<h;y+=4){
          stroke(`M-16 ${y-2} q16 3.5 32 0`,'#612f3277',1.5);
          stroke(`M-16 ${y-1} q16 3.5 32 0`,'#ffecc8bf',.44);
        }
        path(`M-18 52 H18 V${h} H-18Z`,grad(52,h,'#26132688','#271b3200','#ffe3c516'));
        stroke(`M${swing-flare} ${h-3} q${flare} 4 ${flare*2} 0`,ridge,.5);
        c.restore();
      }else{
        const offset=rig.pelvis[0];
        path(`M-${w} 52 H${w} Q${w+offset+.8} 57 ${w+offset-.8} 61 L${offset} 60 L${offset-w+.8} 61 Q${offset-w-.8} 57 -${w} 52Z`,grad(52,61,shade,pleat));
        if(!profile)stroke(`M${offset} 57 v3 l-.8 1.5`,shade,.56);
      }
      // 胯部固定，肩线在换步时向支撑侧微移。
      const lean=rig.spine[0]/18;
      c.transform(1,0,-lean,1,lean*57,0);
      // 侧面沿肩峰、背弧和髋部落笔，保持足够厚度并贴合 Q 版窄肩。
      if(profile){
        c.save();c.scale(side,1);
        fabric(new Path2D('M-3.5 34 C-7.5 35.5 -7.5 41 -6.8 46 Q-6.4 50 -7.2 54 L-7 57 Q-1 59 6.6 56.5 C6.2 50 9.6 43 5 36.5 Q1.8 33 -3.5 34Z'),[0,33],[.8,45],[0,57],7.5);
        path('M-6.1 39 Q-4.6 46 -6.6 54 Q-4 53 -3.6 47Z',seam+'66');
        c.restore();
      }else{
        const panel=new Path2D(`M-${w+.8} 38 Q-4.8 33 0 33.5 Q4.8 33 ${w+.8} 38 C${w+1.5} 43 ${w-.2} 47 ${w+1} 52 Q${w+1.4} 54 ${w} 55 L${w} 57 Q0 59.5 -${w} 57 L-${w} 55 Q-${w+1.4} 54 -${w+1} 52 C-${w-.2} 48 -${w+1.5} 42 -${w+.8} 38Z`);
        fabric(panel,[0,33.5],[lean*6,44],[0,57],w+1.5);
        path(`M-${w} 52 Q-4.5 54 0 53 Q-2.2 55 -${w} 54Z`,seam+'55');
      }
      if(coat){
        for(const s of [-1,1])mirror(s,()=>{
          if(model==='claudia')for(let j=0;j<5;j++){
            const y=39+j*2.9;
            stroke(`M${w-2.3} ${y} q-1.8 1.1 0 2.4 q1.8 -1.3 0 -2.4`,seam+'88',.42);
            stroke(`M${w-2.5} ${y} q-1.5 1.0 0 2.4 q1.5 -1.3 0 -2.4`,glow,.38);
          }
          if(!profile&&!back&&!twin&&(!side||s!==side)){
            const pocket=w-3.9;
            path(`M${pocket} 48.5 l3.2 -.4 v4 q-1.7 .9 -3.2 .3Z`,cloth,seam+'99',.32);
            stroke(`M${pocket} 49.1 l3.2 -.4`,glow,.32);
          }
          path(`M${w} 50 q-.8 1.8 -3.2 2.6 l3.2 -.8 l-1.6 .8 2.4 -.6Z`,seam+'88');
          path(`M${w-.8} 46.5 q-1.6 1.8 -4 2.2 q2.4 .25 4 -.8Z`,seam+'55');
          stroke(`M${w-4} 49.5 q2.4 -.4 3.2 -1.1`,glow,.3);
        });
        stroke(`M-${w} 54.5 Q0 56.2 ${w} 54.5`,seam,.4);
        for(let j=1-w;j<w;j+=1.15)stroke(`M${j} ${55.8-(j/w)**2} v1.6`,glow,.38);
      }
      if(profile){
        c.save();c.scale(side,1);
        path('M-6.5 24 Q-5 29 -6 35 Q1 38 6 36.5 Q5.8 33.8 8.4 32.5 L6.5 27Z',grad(27,36,'#a65d50','#de9881',skin),'#a56851');
        if(coat&&!user&&!has('closed'))path('M3.2 35.5 Q4.8 40 5.3 54 L6 56 Q5.8 49 6.6 42.5 L5 36.5Z','#fff8ee',seam);
        if(has(user?'forest_shirt':'shirt')){
          path('M-4.2 33.8 Q.4 36 5.2 34.8 L6.2 38.6 L3.5 37.5 L.8 39.2 L-4.2 36.5Z','#fff8ee','#b69179',.4);
          if(user&&coat)path('M4.2 36.5 Q5.8 40 7.4 42 L6.6 37.5Z','#fffbef',seam,.36);
          if(coat)stroke('M-2.5 35.5 Q1.6 42 5 43 L5.8 55',glow,.54);
        }
        if(has('bow')||has('tie')){
          path('M5 36.5 L8.4 37.5 L6.8 39.2 L8.4 44.5 L6.8 43.6 L5 38.2Z',silver?'#483059':'#302432',ink);
          oval(6.3,38.4,.72,.78,silver?'#9788b7':gold);
        }
        if(farBag&&(user||twin)){
          stroke('M-2.5 35.5 Q4 45 6.5 51.5',ink,2.0);
          stroke('M-2.5 35.5 Q4 45 6.5 51.5',wear.bag,1.35);
        }
        c.restore();
      }else if(!back){
        c.save();c.translate(center,0);c.scale(side?.84:1,1);
        const open=coat&&!has('closed')&&!user;
        if(coat){
          path(open?'M-4.1 35 H4.1 L4.9 57 H-4.9Z':'M-4.8 35 H4.8 L0 45Z',grad(35,55,'#f0d7be','#fffcf4','#eee2d5'),seam,.48);
          if(user){
            stroke('M-5.2 35 L0 46 L5.2 35 M0 46 V57',seam,1.5);
            stroke('M-5.4 35 L0 46 L5.4 35 M-.45 46 V57',glow,.44);
            stroke('M0 37 V43.5','#ccb6a4',.36);
            oval(.38,39.8,.38,.38,'#fffdf5','#cdb69c',.2);
          }else if(open){
            for(const s of [-1,1])mirror(s,()=>{
              stroke('M4.7 36 Q4.5 48 5.4 56',seam,1.08);
              stroke('M5.02 36 Q4.9 48 5.75 56',glow,.4);
            });
            stroke('M-4.2 53.5 Q0 54.8 4.2 53.5','#e4d4c6',.4);
          }
        }
        if(!twin&&has(user?'forest_shirt':'shirt'))for(const s of [-1,1])mirror(s,()=>path('M0 37 L3.3 34.2 Q5.5 37.8 3.6 39.5Z','#fffdf7','#bd9d92'));
        path('M-2.5 33 L0 36.8 L2.5 33',skin,'#bd8172',.34);
        if(has('bow')||has('tie')){
          path('M0 37.8 L-3.4 37 L-3.4 40.3 L-.8 39.5 L-2.4 45.5 L-.8 44.6 L0 39.5 L1.6 45.5 L2.4 44.6 L.8 39.5 L3.4 40.3 L3.4 37Z',silver?'#483059':'#302432',ink);
          oval(0,38.7,.85,.85,silver?'#9788b7':gold);
        }
        if(coat)for(let y=user?47.5:43.5;y<56;y+=3.9){
          const x=open?-5.4:0;
          if(model==='claudia'){
            path(`M${x-1.0} ${y-.4} q.85 -.55 2.1 .35 q-1.1 1.2 -2.1 .45Z`,'#653b2d',ink,.22);
          }else{
            oval(x,y,.68,.68,seam,glow,.26);oval(x-.18,y-.2,.18,.14,glow);
          }
        }
        c.restore();
      }
      if(has('bag')&&!farBag)satchel();
      function satchel(){
        const b=profile?-side:(back?-1:1)*(silver||model==='claudia'?-1:1);
        c.save();c.scale(b,1);
        const cross=user||twin;
        const strap=profile?'M1 35.5 Q2.5 47 5.2 56.5':cross?'M-6 36 Q1.5 48 9 57':'M6 36 Q8 48 10 57';
        stroke(strap,ink,2.2);stroke(strap,wear.bag,1.45);
        const [dark,,lit]=ramp(wear.bag);
        stroke(strap,lit,.32);
        if(cross&&!profile){c.save();c.translate(6.2,52.8);c.rotate(-.76);path('M-1.05 -.85 H1.05 V.85 H-1.05Z',null,gold,.4);c.restore();}
        c.translate(profile?(farBag?(user?4.2:6.4):5.2):side?9.5:10.5,56);
        c.rotate((swing*b+1.0)*.062);c.scale(profile?(farBag?.52:.78):.78,.78);c.translate(-14,-54);
        // 帆布包的折边、皮包的侧褶和邮差包统一按角色细节绘制。
        const body=grad(52,67,wear.bag,lit,wear.bag,dark);
        const left=user||twin?6:silver?7:5;
        if(!user&&!silver&&!twin)stroke('M10 52 Q14 47.5 18 52',dark,1.45);
        path(`M${left} 54 Q${left} 52 8 52 H20 Q22 52 22 54 L22 65 Q21 67 19 67 H8 Q${left} 67 ${left} 64Z`,body,ink,.6);
        path('M19 54 Q22 62 19 66 Q23 67 22 54Z',dark,ink,.32);
        stroke('M8 63 Q12 66 19 64.8',lit,.38);
        path(`M${left} 54 Q${left} 52 8 52 H20 Q22 52 21 55 L20.5 59 Q14 62 ${left} 59Z`,grad(52,61,lit,wear.bag,wear.bag),dark,.56);
        c.save();c.setLineDash([.65,.57]);
        stroke('M8 54 L8 58 Q13.8 60.3 19.8 58 L20 54',lit,.43);c.restore();
        for(const x of user||silver||twin?[14]:[9,17]){
          path(`M${x-1} 57 h2 v5.8 q-1 1.5 -2 0Z`,dark,ink,.32);
          path(`M${x-1.14} 59 h2.28 v2.38 h-2.28Z`,silver?'#edded8':twin?'#cfd8ee':gold,ink,.32);
          stroke(`M${x} 59.75 v.95`,dark,.6);
        }
        c.restore();
      }
      c.restore();
      if(!side&&rig.grip!==limbs[far].hand)arm(limbs[far]);
      arm(limbs[-far]);
      if(!side&&rig.grip===limbs[far].hand)arm(limbs[far]);
    }
    function headphones(side,back,profile){
      if(!has('headphones')||back)return;
      if(profile){
        c.save();c.scale(Math.sign(side),1);c.translate(0,2);
        path('M-4 31 Q0 36 6.5 34.5 L7.5 33 Q6 39 -5 34Z','#585564',ink);
        oval(1.6,34.8,3.4,4.0,grad(30,39,'#eeeaf5','#646177','#aeb2c8'),ink,.6);
        oval(1.6,34.8,2.2,2.6,'#79768b','#eeebff',.65);
        c.restore();return;
      }
      c.save();c.translate(side*3,2);
      path('M-6.6 31 Q0 43 6.6 31',null,'#474256',2.2);
      for(const s of [-1,1]){
        if(side*s===1)continue;
        oval(5.2*s,34.8,3.2,4.0,grad(30,39,'#eeeaf5','#646177','#aeb2c8'),ink,.62);
        oval(5.2*s,34.8,2.0,2.5,'#79768b','#eeebff',.68);
      }
      c.restore();
    }
    return {head,fall,clothes,headphones};
  }
"""
