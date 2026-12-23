# plays a PCM file in real time (or SOTTO_MIC_SPEED times faster), then room noise, like a microphone would
import os,sys,time,random,struct
K=float(os.environ.get('SOTTO_MIC_SPEED','1'))
data=open(sys.argv[1],'rb').read(); t=time.time(); i=0
o=sys.stdout.buffer
while True:
    c=data[i*640:(i+1)*640]
    if len(c)<640: c=struct.pack('<320h',*[random.randint(-20,20) for _ in range(320)])
    try: o.write(c); o.flush()
    except BrokenPipeError: break
    i+=1; d=t+i*.02/K-time.time()
    if d>0: time.sleep(d)
