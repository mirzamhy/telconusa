// Gelombang WebGL di panel halaman masuk. Diadaptasi dari entri library "Gradient wave WebGL":
// warna biru TelkoNusa, jam dari requestAnimationFrame, diam kalau prefers-reduced-motion.
(() => {
  const c = document.getElementById('wave');
  if (!c) return;
  const gl = c.getContext('webgl', { premultipliedAlpha: false, antialias: false });
  if (!gl) { c.style.background = 'linear-gradient(160deg,#16306e,#2a5bd7 55%,#0e1a3a)'; return; }
  const vs = 'attribute vec2 p;void main(){gl_Position=vec4(p,0.,1.);}';
  const fs = `precision highp float;uniform vec2 r;uniform float t;
  vec3 navy=vec3(.055,.09,.22),deep=vec3(.09,.19,.52),blue=vec3(.17,.38,.9),sky=vec3(.42,.7,.98),ice=vec3(.86,.93,1.);
  float w(float x,float f,float s,float o){return sin(x*f+t*s+o)*.6+sin(x*f*.47-t*s*.63+o*2.1)*.4;}
  float pita(vec2 u,float pos,float lebar,float f,float s,float o){
    float y=u.y-pos-(u.x-.5)*.35+.07*w(u.x,f,s,o);return exp(-y*y/(lebar*lebar));}
  void main(){vec2 u=gl_FragCoord.xy/r;
    vec3 col=mix(navy,deep,smoothstep(.0,.95,u.y)*.9);
    float p1=pita(u,.66,.16,3.2,.21,0.),p2=pita(u,.52,.08,4.6,.27,1.7),p3=pita(u,.78,.05,5.8,.33,3.1),p4=pita(u,.42,.22,2.4,.15,4.4);
    col=mix(col,blue,p4*.55);col=mix(col,blue,p1*.85);col=mix(col,sky,p2*.8);col=mix(col,ice,p3*.55);
    col=mix(col,ice,pow(p2,6.)*.35);col*=mix(.55,1.,smoothstep(.0,.45,u.y));
    col+=(fract(sin(dot(gl_FragCoord.xy,vec2(12.9898,78.233)))*43758.5453)-.5)/255.;
    gl_FragColor=vec4(col,1.);}`;
  const sh = (tipe, src) => { const o = gl.createShader(tipe); gl.shaderSource(o, src); gl.compileShader(o); return o; };
  const pr = gl.createProgram();
  gl.attachShader(pr, sh(gl.VERTEX_SHADER, vs)); gl.attachShader(pr, sh(gl.FRAGMENT_SHADER, fs));
  gl.linkProgram(pr); gl.useProgram(pr);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  const lp = gl.getAttribLocation(pr, 'p'); gl.enableVertexAttribArray(lp); gl.vertexAttribPointer(lp, 2, gl.FLOAT, false, 0, 0);
  const ur = gl.getUniformLocation(pr, 'r'), ut = gl.getUniformLocation(pr, 't');
  const ukur = () => { const d = Math.min(devicePixelRatio, 1.5); c.width = c.clientWidth * d; c.height = c.clientHeight * d; gl.viewport(0, 0, c.width, c.height); };
  new ResizeObserver(ukur).observe(c); ukur();
  const diam = matchMedia('(prefers-reduced-motion: reduce)').matches, t0 = performance.now();
  const frame = now => {
    gl.uniform2f(ur, c.width, c.height); gl.uniform1f(ut, diam ? 8 : (now - t0) / 1000);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
    if (!diam) requestAnimationFrame(frame);
  };
  requestAnimationFrame(frame);
})();
