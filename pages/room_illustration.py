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
    function fall({side,flow,profile,back}){
      if(cut==='short'||cut==='bob')return;
      const tails=cut==='twin',pony=cut==='pony';
      const tint=twin&&!wear.dyed?'#ce8bdc':light;
      for(const s of [-1,1]){
        if(pony?s===1:profile&&s===side)continue;
        c.save();
        c.translate(pony?-side*15:back?-side*3:0,0);c.scale(pony?-(side||1):s,1);
        if(back&&side)c.scale(side===s ? .84:1.03,1);
        c.transform(1,0,s*flow*.024,1,0,0);
        if(tails){c.translate(15,0);c.scale(.68,1);}
        if(pony)c.translate(-12,0);
        const fill=grad(7,61,mid,base,light,mid,tint,mid);
        path('M2 5 C25 -1 19 19 26 30 C37 48 22 49 25 58 Q20 56 21 51 Q18 63 10 61 Q14 58 12 54 Q6 61 -2 58 C5 39 -7 28 2 5Z',fill,deep);
        for(let i=0;i<3;i++){
          c.save();c.translate(5*i,0);
          path('M6 12 C13 31 26 35 11 49 Q6 54 10 59 C2 51 16 45 14 38 Q4 23 6 12',grad(13,59,deep,base,light,base,mid,tint),deep,.28);
          path('M9 25 Q21 38 13 44 Q18 38 9 25',shine);
          path('M12 19 C17 31 25 34 17 46 Q13 53 15 55',null,light,.48);
          c.restore();
        }
        path('M17 11 C21 34 39 36 25 51',null,mid,.37);
        c.restore();
      }
    }
    function head(model,dir,blink){
      const back=dir.startsWith('n'),profile=dir==='e'||dir==='w';
      const side=dir.endsWith('e')?1:dir.endsWith('w')?-1:0;
      const short=cut==='short',turn=profile?9:side?5:0;
      const hair=grad(-9,30,mid,light,base,mid,deep);
      c.save();if(side<0)c.scale(-1,1);
      oval(0,10,18.9,19.2,hair,edge,.62);
      if(short)path('M-17 12 Q-22 20 -16 25 L-17 23 Q-16 29 -9 31 L-10 28 Q0 35 12 29 L11 30 Q20 25 18 14',mid,edge);
      if(!back){
        const face=profile?'M-5 9 Q9 -2 17 10 L17.5 19 L19.6 22 Q20 22.6 18 23 L17.4 26 Q17 31 14.5 31.6 Q6 31 0 25Z':
          side?'M-12 10 Q0 -3 17 10 Q20 22 15 27 Q11 31 7 32 Q1 32 -9 25Z':
          'M-15 10 Q0 -4 15 10 Q17 23 11 26.5 Q3 32 0 32.3 Q-3 32 -11 26.5 Q-17 23 -15 10Z';
        path(face,grad(10,32,'#e59179','#ffdec6',skin,'#fff2e8'),'#a4564b',.48);
        const ear=profile?1:turn-14;
        oval(ear,22,2.9,3.6,skin,'#b97062');
        path(`M${ear-1.4} 22 q1 -3 2 0 l-1 1`,null,'#e5a08d');
        if(has('earrings'))oval(ear,25,1,1,wear.rim||gold,ink);
        for(const s of profile?[-1]:[-1,1]){
          const far=side&&s===1,x=profile?12.8:turn+s*(far?6:6.6);
          c.save();c.translate(x,20.6);c.scale(s*(profile ? .67:far ? .77:1),expression==='focus' ? .82:1);
          oval(.8,4.1,3.3,1.2,'#ff928547');
          const colors=irises[twin&&s*(side||1)>0?'amber':model];
          const [lash,,,spark]=colors;
          path(expression==='frown'?'M-3 -4 Q0 -6 3 -6':'M-3 -5 Q0 -6.8 3 -5.5',null,deep,.57);
          if(blink||expression==='sleep')path('M-3 0 Q0 2.6 3.8 0',null,ink,.9);
          else{
            path('M-3.6 0 Q-1 -6 3.5 -2 Q4 3.8 0 3.6 Q-3 3 -3.6 0','#fffafa');
            oval(0,.1,2.84,3.56,grad(-3,3.6,...colors),lash,.36);
            oval(0,-.37,1.52,2.4,lash);oval(-1.17,-1.62,1.04,.94,'white');
            oval(1.4,1.52,.65,.49,spark);oval(.2,2.7,.65,.27,'white');
            path('M-3.9 .4 Q-2 -5.7 3 -3.1 L4.5 -3.65 L3.7 -2 Q4 .2 3 1 Q2 -5.3 -3.9 .4',ink);
          }
          if(has('glasses')){
            path('M-4.9 -2.7 Q0 -4.1 4.9 -2.8 L4.3 2 Q3 5 -3.3 3.7 Q-5 3 -4.9 -2.7Z','#efeaff19',wear.rim||'#75657d',.64);
            path('M-4 -2.3 L2 -2.8',null,'#fffafa',.4);
          }
          c.restore();
        }
        if(has('glasses'))path(profile?'M10 19L1 18':`M${turn-2} 20 h4`,null,wear.rim||'#77667d',.6);
        c.save();c.translate(profile?16.5:turn*1.45,27);
        if(profile)c.scale(.48,1);
        path(expression==='smile'?'M-2 0 Q0 3 2 0':expression==='frown'?'M-1 1 Q0 -1 1 1':'M-1 0 Q0 .65 1 0',null,'#ae5f58',.5);
        c.restore();
      }
      // 发束从分缝向外铺开，侧面保留耳前的鬓发。
      const part=side?turn:short?-4:silver?2:0;
      for(const s of [-1,1])mirror(s,()=>{
        const spread=back?0:part*s;
        const end=back?29:short?24:cut==='bob'?36:cut==='long'?40:27;
        if(profile&&s>0)return;
        path(`M${spread} -8 Q22 -7 19 15 Q18 22 21 ${end} Q13 ${end-4} 13 16 Q3 10 ${spread} -8`,hair,deep);
        if(back||profile&&s<0){
          path('M0 -8 C17 -7 19 9 12 23 Q9 28 1 30 Q6 23 2 13',hair);
          for(let i=0;i<3;i++)path(`M0 -8 Q${9+i*7} 3 ${i*5} 27`,null,mid,.39);
          return;
        }
        for(let i=2;i>=0;i--){
          const x=spread*(1-i*.22)+i*5,y=short?17+i:15+i;
          path(`M${spread} -8 Q${x+6} -4 ${x+4} 7 Q${x+4} 12 ${x+7} ${y} Q${x-2} 13 ${x-2} 4`,hair,deep,.33);
          path(`M${spread} -7 Q${x+3} -1 ${x+2} 7`,null,light,.48);
        }
      });
      if(back&&cut==='long'){
        path('M-16 11 C-19 35 4 37 -5 58 C6 55 6 44 10 36 Q17 24 17 10',grad(10,57,base,mid,base,light,mid));
        for(const s of [-1,1])mirror(s,()=>{
          path('M15 9 C22 29 -7 30 1 51 Q-5 43 1 32 C4 27 13 25 15 9',grad(9,51,base,light,base,mid),mid,.4);
          path('M13 12 C10 28 -4 22 2 45',null,light,.55);
        });
      }
      if(!back&&profile)path('M6 -7 Q12 9 1 20 L2 14 Q-6 23 -13 21 Q-18 13 -14 3',hair,deep);
      if(!back&&profile){
        path('M5 -7 Q19 -2 20 16 Q15 14 12 7 Q13 12 11 15 Q7 10 5 -7',hair,mid,.4);
        path('M7 -5 Q12 3 4 17 L5 11 Q2 17 -3 19',hair,mid,.46);
      }
      if(back&&side){
        path('M16 18 Q20 19 16 24 Q14 26 12 26Z',skin,'#b3675d');
        path('M9 -6 Q20 5 13 22 L13 17 Q9 28 1 30 Q10 14 9 -6',hair,deep,.36);
      }
      if(!back&&!profile&&cut==='bob'){
        path('M-11 3 Q-13 13 -8 16 L-4 15 L-3 17 L3 16 L5 13 L7 15 L10 14 L9 3',hair,mid,.38);
      }
      if(!back&&!profile)path(`M${part} -8 q-6 13 3 25 q-1 -5 1 -10 Q${part+7} -2 ${part} -8`,hair,mid,.44);
      for(let i=-15;i<=15;i+=3){
        const y=1+i*i*.018+Math.sin(i*4)*.54;
        path(`M${i} ${y} l1.5 -1 l1 1.3 l-2 1Z`,i%2?light:shine);
      }
      if(short){
        for(const s of [-1,1])mirror(s,()=>{
          if(!profile||s<0)path('M-1 -8 Q14 -11 19 5 L23 11 Q17 9 15 6 Q17 12 20 15 Q12 11 11 6',hair,deep,.45);
        });
      }
      if(short||twin)path('M0 -8 Q-7 -18 -14 -10 Q-8 -16 0 -8 Q4 -17 11 -11',null,deep,.68);
      if(cut==='twin'||cut==='pony'&&(side||back))for(const s of cut==='pony'||profile?[-1]:[-1,1]){
        const x=cut==='pony'?(side?-15:0):s*16-turn*.98;
        oval(x,5,6.8,6.6,grad(-2,11,base,light,mid,deep),deep);
        path(`M${x-6} 7 q9 1 10 -6 m-8 8 q7 0 9 -6`,null,mid,.55);
      }
      c.restore();
      if(!has('hairpin')||dir==='e')return null;
      const x=(back?-1:1)*(profile?6:back&&side?14+side*5:side===1?17:14),y=6;
      c.save();c.translate(x,y);
      if(model==='user')oval(0,0,3.5,2.2,wear.pinColor||gold,edge);
      else if(silver){
        for(const a of [-.55,.55]){
          c.rotate(a);oval(0,0,4.5,2,null,deep,1.6);oval(0,0,4.5,2,null,wear.pinColor||'white',.95);c.rotate(-a);
        }
      }else if(twin)path('M0 -5 L1.3 -1.3 L5 0 L1.3 1.3 L0 5 L-1.3 1.3 L-5 0 L-1.3 -1.3Z',wear.pinColor||'#fffdfa',deep,.6);
      else{
        path('M0 4 L-5 2 L-5 7 L-1 5 L-3 15 L0 13 L1 6 L4 15 L6 14 L2 5 L5 7 L5 2Z','#382837',ink);
        for(let i=0;i<5;i++){c.rotate(Math.PI*.4);oval(0,-2.3,1.95,2.15,wear.pinColor||'#ffa048','#bf5738');}
        oval(0,0,1.4,1.4,'#ffed94');
      }
      c.restore();return [x,y];
    }
    function clothes(rig,model){
      const {side,profile,back,limbs,bob,far,swing}=rig;
      const user=model==='user',coat=has(user?'forest_cardigan':'cardigan');
      const [seam,cloth,glow]=wear.knit;
      const knit=twin&&coat?grad(32,56,'#a6d8ff','#80afe8','#9d79c5'):grad(32,58,glow,cloth,cloth,seam);
      const [shade,pleat,ridge]=wear.skirt;
      const w=profile?7:side?10:11,center=side*(profile?7:3);
      const stroke=(d,color,width)=>path(d,null,color,width);
      function leg({hip,knee,ankle,toe:[x,y]}){
        const d=`M${hip} Q${knee} ${ankle}`;
        stroke(d,ink,user?9.3:7);
        stroke(d,user?pleat:has('tights')?wear.sock:skin,user?8.4:6.1);
        if(user){
          stroke(`M${hip[0]-2} ${hip[1]} Q${knee[0]-3} ${knee[1]} ${ankle[0]-2} ${ankle[1]}`,ridge,1);
          stroke(`M${ankle[0]-3} ${ankle[1]-1} h6`,shade,1.2);
          stroke(`M${knee[0]-3} ${knee[1]} l4 1 -3 1`,shade,.55);
        }
        if(has('socks')&&!user){
          stroke(`M${along(hip,knee,ankle,.7)} L${ankle}`,wear.sock,6.3);
          oval(...along(hip,knee,ankle,.7),3.2,.8,'#d4d6e9');
        }
        if(!has('shoes')&&!has('sneakers')){oval(x,y,3.4,2.6,skin,ink);return;}
        c.save();c.translate(x,y);c.scale(side||Math.sign(x)||1,1);
        path('M-4 -4 Q-2 -2 2 -4 Q8 -2 6 2 Q2 4 -4 2Z',grad(-4,3,ramp(wear.shoe)[2],wear.shoe,ink),ink,.65);
        stroke('M-3 1.6 Q1 2.9 6 1.3',twin?'white':'#221e2b',twin?1.6:1);
        if(!user&&!twin)oval(.5,-2.3,2.3,1.4,wear.sock);
        stroke('M-2 -2 Q0 -3 3 -2',twin?'white':wear.shoe,1);
        oval(3,-.5,1.55,.45,'#ffffff99');c.restore();
      }
      function arm({shoulder,elbow,palm:[x,y],hand}){
        const d=`M${shoulder} Q${elbow} ${x} ${y-5}`;
        oval(x,y,2.65,3.26,skin,'#ac635a');
        if(!coat&&has('tee')){
          stroke(d,ink,5.5);stroke(d,skin,4.8);
          stroke(`M${shoulder} L${elbow}`,seam,8);stroke(`M${shoulder} L${elbow}`,knit,7);
        }else{
          stroke(d,seam,8.6);stroke(d,knit,7.6);
          stroke(`M${elbow} L${x-1} ${y-5}`,glow,1);
          path(`M${x-3.7} ${y-5} h7.4 v3.3 h-7.4Z`,knit,seam);
        }
        if(hand==='left'&&(has('watch')||has('bracelet'))){
          stroke(`M${x-2.7} ${y-1} h5.4`,twin?wear.watch:'#784530',1.3);
          oval(x,y-1,twin ? .8:1.8,twin ? .8:1.8,'#fffae5',wear.watch,.8);
        }
      }
      leg(limbs[far]);leg(limbs[-far]);arm(limbs[far]);
      c.save();c.translate(0,bob);
      if(has('skirt')){
        const h=silver?83:twin?68:74,r=profile?13:17;
        const outline=new Path2D(`M-10 49 H10 L${r+swing} ${h-2} q${-r} 4 ${-2*r} 0Z`);
        paint(outline,pleat,ink,.75);c.save();c.clip(outline);
        for(let i=-5;i<5;i++){
          const x=i*r/5+swing;
          const g=c.createLinearGradient(x,h,x+r/5,h);
          [shade,pleat,ridge].forEach((v,k)=>g.addColorStop(k/2,v));
          path(`M${i*2} 49 h2 L${x+r/5} ${h} H${x}Z`,g,shade,.26);
          if(model==='claudia')stroke(`M${i*2} 49 L${x} ${h}`,'#fff1c7ac',.53);
        }
        if(model==='claudia')for(let y=56;y<h;y+=4){
          stroke(`M-19 ${y-2} q19 4 38 0`,'#612f3277',1.7);
          stroke(`M-19 ${y-1} q19 4 38 0`,'#ffecc8bf',.46);
        }
        c.restore();
      }else path(`M-${w} 49 H${w} L${w-1} 61 Q0 59 -${w-1} 61Z`,pleat,shade);
      path(`M-${w} 35 Q0 26 ${w} 35 L${w+1} 55 Q0 57 -${w+1} 55Z`,knit,seam,.7);
      if(coat)for(const s of [-1,1])mirror(s,()=>{
        for(let j=0;j<4;j++)stroke(`M${w-2-j*1.4} 36 l.6 17`,'#ffffff38',.42);
        for(let j=0;j<5;j++)stroke(`M${w-3} ${36+3*j} q-2 1 0 3`,glow,.5);
      });
      if(!back){
        c.save();c.translate(center,0);c.scale(profile ? .35:side ? .86:1,1);
        const open=coat&&!has('closed')&&!user;
        if(coat)path(open?'M-5 32 H5 L6 55 H-6Z':'M-6 32 H6 L0 43Z','#fffbec',seam,.65);
        if(!twin&&has(user?'forest_shirt':'shirt'))for(const s of [-1,1])mirror(s,()=>path('M0 34 L4 31 Q8 39 5 39Z','#fffdf7','#bd9d92'));
        if(has('bow')||has('tie')){
          path('M0 35 L-4 34 L-4 38 L-1 37 L-3 44 L-1 43 L0 37 L2 44 L3 43 L1 37 L4 38 L4 34Z',silver?'#483059':'#302432',ink);
          oval(0,36,1,1,silver?'#9788b7':gold);
        }
        if(twin&&has('tee')&&(!coat||open))stroke('M-3 42 Q0 43 3 42 M-2 42 V48 M2 42 V48 M-3 48 Q0 47 3 48','#726591',.56);
        if(coat)for(let y=42;y<55;y+=4)oval(open?-7:0,y,.87,.87,seam,glow,.25);
        c.restore();
      }
      if(has('bag')){
        const b=profile?-side:(back?-1:1)*(silver||model==='claudia'?-1:1);
        c.save();c.scale(b,1);
        const strap=user||twin?'M-8 33 L12 55':'M8 33 L13 55';
        stroke(strap,ink,2.7);stroke(strap,wear.bag,1.8);
        const [dark,,lit]=ramp(wear.bag);
        path('M6 54 Q6 52 8 52 H20 Q22 52 22 54 V65 Q22 67 20 67 H8 Q6 67 6 65Z',grad(52,67,lit,wear.bag,dark),ink,.7);
        path('M6 54 H22 V59 Q14 62 6 59Z',wear.bag,dark,.8);
        path(twin?'M14 56 l.8 2.4 2.3 .6 -2.3 .7 -.8 2.3 -.7 -2.3 -2.4 -.7 2.4 -.6Z':'M13 59 h2 v3 h-2Z',twin?'white':gold,ink);
        c.restore();
      }
      c.restore();arm(limbs[-far]);
    }
    function headphones(side,back){
      if(!has('headphones')||back)return;
      c.save();c.translate(side*4,0);
      path('M-8 31 Q0 45 8 31',null,'#474256',2.6);
      for(const s of [-1,1]){
        if(side*s===1)continue;
        oval(6*s,35,3.8,4.8,grad(30,40,'#eeeaf5','#646177','#aeb2c8'),ink,.7);
        oval(6*s,35,2.4,3.1,'#79768b','#eeebff',.75);
      }
      c.restore();
    }
    return {head,fall,clothes,headphones};
  }
"""
