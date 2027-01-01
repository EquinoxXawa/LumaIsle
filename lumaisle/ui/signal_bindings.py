"""桌面事件与下拉栏的连接。动作只响应显式点击，不执行通知里的命令或网址。"""
import time
from pathlib import Path
from PySide6 import QtCore, QtGui

from ..core.config import cfg
from .signal_flow import protected
from .theme import G


def bind(ctx, retry_lyrics, lyric_key):
    i, pages, events = ctx.island, ctx.pages, ctx.desktop

    def power(kind,level):
        if kind=='saver':
            i.activity(dict(orbit='power',glyph=G.BOLT,title='节电模式',body='已开启' if level else '已退出',target='sys'))
        else:
            internal = [m for m in ctx.brightness.monitors if m.get('method')=='wmi']
            # 没有可明确匹配的内屏时只读，不把亮度操作误发到其他显示器。
            device = internal[0]['id'] if len(internal)==1 else '@readonly'
            i.activity(dict(type='brightness',value=level/100.,glyph=G.SUN,device=device,
                            name=internal[0]['name'] if len(internal)==1 else '系统亮度 · 只读'),1.8)
    i.power_changed.connect(power)

    def change_meter(kind,value,device):
        if kind=='volume':
            pages['ctl']._set_vol(value)
        elif kind=='brightness' and device!='@readonly':
            ctx.brightness.set(device, round(value*100))
    i.meter_changed.connect(change_meter)

    def action(key, badge):
        if key=='mute':
            ctx.audio.toggle_mute()
            return
        if not badge or badge.masked:
            return
        ticket=i._action_ticket
        def done(ok, caption='已请求', reason='系统未接受请求，请检查设置后重试。'):
            i._action_result(badge,key,ticket,ok,caption,reason)
        def valid():
            return (i.action_current(badge) and i._action_ticket==ticket and not protected(i.compact.privacy))
        try:
            if key in ('ocr','keep_image') and valid():
                from .floaters import image_command
                image_command(i,key,badge)
            elif key in ('keep','paths','lrc') and valid():
                files=badge.payload
                if not isinstance(files,tuple) or not files:
                    done(False,reason='文件列表已失效。');return
                if key=='keep':
                    new=ctx.stash.add_files(files)
                    done(bool(new),f'已暂存 {len(new)} 项','文件已暂存或已不可用。')
                elif key=='paths':
                    cb=QtGui.QGuiApplication.clipboard();text='\n'.join(files);cb.setText(text)
                    done(cb.text()==text,'已复制')
                elif not i.compact.media.get('title'):
                    done(False,reason='请先播放要绑定歌词的曲目。')
                else:
                    ctx.hub.attach_lyrics(files[0],'main');done(True,'正在读取')
            elif key in ('note','translate','qr') and valid() and isinstance(badge.payload,str):
                if key=='note':done(bool(ctx.stash.add_note(badge.payload)),'已保存')
                elif key=='translate':
                    if 'trans' not in i.nav.keys():
                        done(False,reason='请先在设置中启用翻译页。');return
                    text=badge.payload
                    if ctx.hub.prompt and ctx.hub.prompt.badge is badge:ctx.hub.prompt.close()
                    else:i.orbit.dismiss()
                    i.follow('trans','text');pages['trans'].input.setPlainText(text)
                else:
                    from ..services.short_qr import render
                    cb=QtGui.QGuiApplication.clipboard();image=render(badge.payload);ctx.hub.own_shot=time.monotonic();cb.setImage(image)
                    done(cb.image()==image,'已复制二维码')
            elif key=='permissions':
                done(QtGui.QDesktopServices.openUrl(QtCore.QUrl('ms-settings:privacy')))
            elif key=='retry_lyrics':
                if lyric_key()==badge.payload:
                    done(retry_lyrics(),'已请求','当前歌曲暂时无法重试。')
                else:
                    done(False,reason='歌曲已切换，请打开当前歌词。')
            elif key=='details':
                i.follow(*badge.route)
            elif key=='source' and badge.payload in ('qq','wechat'):
                done(bool(ctx.notify.open(badge.payload)),reason='未能唤起应用，请检查来源设置。')
            elif key=='webmail':
                from .pages.notices import MailNoticePage
                url=MailNoticePage.webmail_url(badge.payload or '')
                done(bool(url and QtGui.QDesktopServices.openUrl(QtCore.QUrl(url))))
            elif key=='copy_translation' and badge.payload and valid():
                cb=QtGui.QGuiApplication.clipboard()
                cb.setText(badge.payload)
                done(cb.text()==badge.payload,'已复制','剪贴板暂不可用，请重试。')
            elif key in ('folder','drive') and badge.payload:
                target=Path(badge.payload)
                folder=target if key=='drive' else target.parent
                if not folder.is_absolute() or folder.drive.startswith('\\\\'):
                    done(False,reason='此目录不是可用的本地路径。')
                    return
                from ..core.bg import run_bg
                def opened(exists):
                    if valid():
                        done(exists and QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(folder))),
                             reason='目录不存在或无法打开。')
                run_bg(folder.is_dir,on_done=opened,on_error=lambda _:opened(False))
            elif key=='copy_image' and badge.payload and valid():
                from ..core.bg import run_bg
                import ctypes
                initial=ctypes.windll.user32.GetClipboardSequenceNumber()
                def copy(image):
                    if not valid():
                        return
                    if image is None or image.isNull():
                        done(False,reason='图片不可用，请检查保存位置。')
                    elif ctypes.windll.user32.GetClipboardSequenceNumber()!=initial:
                        done(False,reason='剪贴板已变化，未覆盖。')
                    else:
                        cb=QtGui.QGuiApplication.clipboard()
                        ctx.hub.own_shot=time.monotonic()
                        cb.setImage(image)
                        done(cb.image()==image,'已复制','剪贴板未确认写入，请重试。')
                run_bg(QtGui.QImage,badge.payload,on_done=copy,on_error=lambda _:copy(None))
            elif key=='outputs':
                i.follow('ctl')
                QtCore.QTimer.singleShot(420,lambda:pages['ctl']._out_menu() if i.expanded and i._page_key=='ctl' else None)
            else:
                done(False,reason='当前状态下不可用。')
        except (RuntimeError,OSError,ValueError,TypeError):
            done(False,reason='无法完成操作，请重试。')
    i.signal_action.connect(action)

    targets={'wifi':(G.WIFI,'ctl'),'network':(G.GLOBE,'net'),'weather':(G.CLOUD,'weather'),
             'storage':(G.OPEN,'sys'),'display':(G.MONITOR,'sys'),'power':(G.BOLT,'sys'),
             'resource':(G.PULSE,'sys'),'keyboard':(G.WINDOWS,'ctl'),'mail':(G.MAIL,'mail_accounts'),
             'error':(G.MAIL,'mail_accounts'),'reminder':(G.BELL,'settings')}

    def show(source,title,body,extra):
        icon,target = targets[source]
        if source=='reminder':
            pages['settings'].remind_status.setText('已到提醒时间')
        if source=='mail' and not cfg.get('mail.notice_enabled',True):
            return
        if source=='weather' and target not in i.nav.keys():
            return
        actions = (('打开设备','drive'),) if source=='storage' and extra else ()
        tone = 'error' if source=='error' else 'warning' if source=='resource' or '不足' in title else 'info'
        i.activity(dict(glyph=icon,orbit=source,title=title,body=body,sub=body,target=target,
                        actions=actions,tone=tone,payload=extra,item='signals' if source=='reminder' else None,
                        gauge=extra if source=='power' else None,passive=True),4.)
    events.changed.connect(show)
    ctx.radio.changed.connect(events.radio)
    ctx.weather.updated.connect(events.weather)
    ctx.perf.updated.connect(events.perf)
    ctx.mailcheck.checked.connect(events.mail)

    def on_output(old,new):
        text=f'{old}  →  {new}\n当前音量 {ctx.audio.volume():.0%}'
        i.activity(dict(glyph=G.VOLUME,orbit='audio',title='输出设备已切换',body=text,sub=new,
                        target='ctl',actions=(('切换设备','outputs'),)),3.)
    ctx.audio.output_changed.connect(on_output)

    bad=set()
    def health(status):
        if status.get('ok'):
            bad.clear()
            return
        failed={x['name'] for x in ctx.lifecycle.snapshot() if x['status'] in ('degraded','failed')}
        if failed-bad:
            i.activity(dict(orbit='error',title='后台服务异常',glyph=G.PULSE,tone='warning',
                            body='、'.join(sorted(failed-bad))+' · 在高级设置中重试。',target='settings',item='advanced'))
        bad.clear();bad.update(failed)
    ctx.lifecycle.health_changed.connect(health)
    previous = [len(ctx.stash.files),len(ctx.stash.notes)]
    def stash():
        counts=[len(ctx.stash.files),len(ctx.stash.notes)]
        for n,kind in enumerate(('文件','笔记')):
            if counts[n]>previous[n]:
                i.activity(dict(glyph=G.CLIP,orbit='stash',title='已加入中转站',target='clip',
                                body=f'新增 {counts[n]-previous[n]} 项{kind} · 共 {counts[n]} 项',
                                item='notes' if n else 'files'),3.)
        previous[:]=counts
    ctx.stash.changed.connect(stash)
