"""QWeather HTTP adapter; location and forecast data are never invented by an LLM."""
import base64
import json
import math
import os
import re
import time
from datetime import datetime,timedelta
from pathlib import Path
from urllib.parse import urlsplit
import aiohttp
from services.time_tool import get_current_time
from services.tool_cache import cached_tool

WEATHER_CITY_PROMPT='你想查询哪个城市的天气？例如“长春明天天气怎么样”。'

def last_tool_sources(history,tool):
    for message in reversed(history):
        if getattr(message,'role',None)=='assistant':
            return [s for s in (getattr(message,'sources_json',None) or []) if isinstance(s,dict) and s.get('tool')==tool]
    return []

class WeatherError(ValueError):pass

def configuration():
    host=os.getenv('QWEATHER_HOST','').strip().removeprefix('https://').rstrip('/')
    if not re.fullmatch(r'[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*\.qweatherapi\.com',host):
        raise WeatherError('天气服务尚未配置。请在电脑端 .env 配置 QWEATHER_HOST 和天气凭证后重启服务。')
    api_key=os.getenv('QWEATHER_API_KEY','').strip()
    private=os.getenv('QWEATHER_PRIVATE_KEY_PATH','').strip()
    kid=os.getenv('QWEATHER_KEY_ID','').strip();project=os.getenv('QWEATHER_PROJECT_ID','').strip()
    developer=os.getenv('QWEATHER_DEVELOPER_ID','').strip()
    if private and kid and project:
        if not developer:raise WeatherError('天气JWT缺少开发者ID，请配置 QWEATHER_DEVELOPER_ID；它与项目ID不同。')
        try:
            from cryptography.hazmat.primitives.serialization import load_pem_private_key
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
            path=Path(private)
            if not path.is_absolute():path=Path(__file__).resolve().parents[1]/path
            key=load_pem_private_key(path.read_bytes(),password=None)
            if not isinstance(key,Ed25519PrivateKey):raise ValueError('wrong key type')
            encode=lambda value:base64.urlsafe_b64encode(value).rstrip(b'=').decode()
            head=encode(json.dumps({'alg':'EdDSA','kid':kid},separators=(',',':')).encode())
            body=encode(json.dumps({'iss':developer,'sub':project,'iat':int(time.time())-30,'exp':int(time.time())+600},separators=(',',':')).encode())
            signed=head+'.'+body
            return 'https://'+host,{'Authorization':'Bearer '+signed+'.'+encode(key.sign(signed.encode()))}
        except Exception as error:raise WeatherError('天气JWT凭证读取失败，请检查电脑端配置；密钥不要填到网页。') from error
    if api_key:return 'https://'+host,{'X-QW-Api-Key':api_key}
    raise WeatherError('天气服务尚未配置凭证。请在电脑端配置天气JWT凭证或 QWEATHER_API_KEY 后重启服务。')

def location_query(question,history):
    text=question.strip()
    text=re.sub(r'天气|气温|温度|几度|多少度|会不会下雨|会下雨吗|下雨|降雨|下雪|降雪|刮风',' ',text)
    text=re.sub(r'\d{4}[-年/]\d{1,2}[-月/]\d{1,2}日?|今天|今日|明天|后天|现在|当前|实时|这周|本周|周末|未来\d+天|最近|一周|七天|三天|怎么样|怎样|如何|多少|是什么|帮我|请问|查询|查一下|看看|告诉我|查查|的|呢|呀|啊|[？?。，,\s]','',text)
    text=re.sub(r'适合.*|建议.*|能不能.*|是否.*|可以.*|穿什么.*|怎么穿.*','',text)
    text=re.sub(r'^(?:那|那么|在)','',text).strip()
    if text and len(text)<=40 and not re.search(r'哪里|这里|这儿|那边|那里|当地|我这|这边|什么|怎么|适不适合|要不要|冷不冷|热不热',text):return text
    sources=last_tool_sources(history,'weather')
    return sources[0].get('location_query') if sources else None

async def request(path,params=None):
    host,headers=configuration()
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5)) as session:
            async with session.get(host+path,params=params or {},headers=headers,allow_redirects=False) as response:
                if response.status in (401,403):raise WeatherError('天气接口授权失败，请检查天气凭证和项目权限。')
                if response.status==429:raise WeatherError('天气接口额度或频率受限，请稍后再试。')
                if response.status!=200:raise WeatherError('天气接口暂不可用，请稍后重试。')
                data=await response.json()
                if not isinstance(data,dict):raise WeatherError('天气接口返回格式异常，请稍后重试。')
                code=str(data.get('code','200'))
                if code in ('401','403'):raise WeatherError('天气接口授权失败，请检查天气凭证和项目权限。')
                if code=='429':raise WeatherError('天气接口额度或频率受限，请稍后再试。')
                return data
    except WeatherError:raise
    except (aiohttp.ClientError,asyncio.TimeoutError,ValueError) as error:
        raise WeatherError('天气接口连接超时或返回异常，请稍后重试；本次没有取得可用天气。') from error

def escape(value):
    return re.sub(r'([\\`*_{}\[\]<>|])',r'\\\1',str(value))

def value_unit(value):
    if not isinstance(value,dict) or not isinstance(value.get('value'),(float,int)) or isinstance(value.get('value'),bool) or not math.isfinite(value['value']):raise WeatherError('天气数据缺少有效温度，请稍后重试。')
    return f"{value['value']:g}{escape(value.get('unit',''))}"

def attribution_links(data):
    metadata=data.get('metadata')
    values=metadata.get('attributions',[]) if isinstance(metadata,dict) else []
    links=[x for x in values if isinstance(x,str) and urlsplit(x).scheme=='https' and re.fullmatch(r'[a-zA-Z0-9./:?=&%_#-]+',x.removeprefix('https://'))]
    return links or ['https://developer.qweather.com/attribution.html']

def weather_lines(data,forecast,target):
    lines=[]
    if forecast:
        rows=data.get('days')
        if not isinstance(rows,list):raise WeatherError('天气接口暂未返回有效预报，请稍后重试。')
        selected=next((r for r in rows if isinstance(r,dict) and isinstance(r.get('daytime'),dict) and isinstance(r['daytime'].get('forecastStartTime'),str) and r['daytime']['forecastStartTime'][:10]==target),None)
        if selected is None:raise WeatherError('天气接口暂未返回所选日期的预报，请稍后重试。')
        for label,key in [('白天','daytime'),('夜间','nighttime')]:
            part=selected.get(key,{})
            if not isinstance(part,dict) or not isinstance(part.get('condition'),dict) or not isinstance(part['condition'].get('text'),str):raise WeatherError('天气预报数据不完整，请稍后重试。')
            lines.append(f"- {label}：{escape(part['condition']['text'])}，{value_unit(part.get('temperatureMin'))}～{value_unit(part.get('temperatureMax'))}")
    else:
        condition=data['condition'].get('text') if isinstance(data.get('condition'),dict) else None
        if not isinstance(condition,str) or not isinstance(data.get('validTime'),str):raise WeatherError('天气数据不完整，请稍后重试。')
        try:
            stamp=datetime.fromisoformat(data['validTime'].replace('Z','+00:00'))
            if stamp.tzinfo is None or not -600 <= (get_current_time()-stamp).total_seconds() <= 7200:raise ValueError()
        except (ValueError,TypeError):raise WeatherError('天气接口的数据时间过旧或异常，本次不作为实时天气展示。')
        lines.extend([f'- 天气：{escape(condition)}',f"- 温度：{value_unit(data.get('temperature'))}",f"- 数据时间：{escape(data['validTime'])}"])
        if data.get('feelsLike'):lines.append(f"- 体感：{value_unit(data['feelsLike'])}")
    return lines

async def get_weather(question,history=()):
    if re.search(r'几点.{0,5}(雨|雪)|几时|小时|分钟|预警|台风|空气质量',question):
        raise WeatherError('当前天气快查支持实时天气和指定日期的逐日预报，暂不提供逐小时降雨、预警或空气质量数据。')
    city=location_query(question,history)
    if not city:return {'answer':WEATHER_CITY_PROMPT,'sources':[],'cached':False}
    now=get_current_time()
    date_match=re.search(r'(\d{4})[-年/](\d{1,2})[-月/](\d{1,2})日?',question)
    offset=2 if '后天' in question else 1 if '明天' in question else 0
    if date_match:
        try:offset=(datetime(*map(int,date_match.groups())).date()-now.date()).days
        except ValueError:raise WeatherError('日期无效，请提供正确的年月日。')
    if '昨天' in question or offset<0 or offset>9:raise WeatherError('当前天气工具支持实时及未来10天预报，请指定这个范围内的日期。')
    # Do not silently interpret a week/weekend request as current weather.
    if re.search(r'周末|本周|这周|未来|一周|七天|三天',question):raise WeatherError('请先指定具体日期，例如“长春明天天气”。当前入口按指定日期查询。')
    configuration() # Missing credentials never hits cached data from a different project.
    async def lookup():
        value=await request('/geo/v2/city/lookup',{'location':city,'lang':'zh','number':5})
        if value.get('code')!='200' or not isinstance(value.get('location'),list) or not value['location']:raise WeatherError('没有找到这个城市，请补充省份或准确地名。')
        if not all(isinstance(p,dict) and isinstance(p.get('name'),str) for p in value['location']):raise WeatherError('城市接口返回格式异常，请稍后重试。')
        return value
    places,_=await cached_tool('weather-geo',{'city':city},lookup,86400)
    candidates=places.get('location',[])
    if places.get('code')!='200' or not candidates:raise WeatherError('没有找到这个城市，请补充省份或准确地名。')
    exact=[p for p in candidates if p.get('name','').removesuffix('市')==city.removesuffix('市')]
    if len(candidates)>1 and len(exact)!=1:
        names='、'.join(escape(p.get('adm1','')+p.get('adm2','')+p.get('name','')) for p in candidates[:4])
        return {'answer':f'这个地名有多个匹配：{names}。请补充省份或城市。','sources':[],'cached':False}
    place=exact[0] if len(exact)==1 else candidates[0]
    try:
        lat,lon=float(place['lat']),float(place['lon'])
        if not math.isfinite(lat+lon) or not -90<=lat<=90 or not -180<=lon<=180:raise ValueError()
    except (KeyError,ValueError,TypeError):raise WeatherError('城市接口缺少有效坐标，请稍后重试。')
    # Chinese relative dates refer to the user's CST date; the API returns local dates.
    target=(now+timedelta(days=offset)).date().isoformat()
    forecast=bool(offset or '今天' in question or date_match)
    endpoint=f"/weather/v1/{'daily' if forecast else 'current'}/{lat:.2f}/{lon:.2f}"
    async def load():
        data=await request(endpoint,{'lang':'zh','localTime':'true',**({'days':10} if forecast else {})})
        weather_lines(data,forecast,target) # Validate before caching; a broken response must be retryable.
        return {'data':data,'retrieved_at':get_current_time().isoformat()}
    bundle,cached=await cached_tool('weather-data',{'city':place.get('id'),'endpoint':endpoint,'date':target},load,300)
    data=bundle['data'];name=escape(place.get('name',city));lines=[f'### {name} · {target}{"预报" if forecast else "实时天气"}']
    lines.extend(weather_lines(data,forecast,target))
    links=attribution_links(data)
    lines.append(f"\n来源：[和风天气]({links[0]}) · 获取时间：{escape(bundle['retrieved_at'])}"+(' · 缓存数据（最长5分钟）' if cached else ''))
    if len(links)>1:lines.append('数据归因：'+'、'.join(f'[来源{i+1}]({url})' for i,url in enumerate(links)))
    attribution=data.get('metadata',{}).get('attributions',[]) if isinstance(data.get('metadata'),dict) else []
    notices=[escape(item) for item in attribution if isinstance(item,str) and not item.startswith('https://')]
    if notices:lines.append('数据声明：'+'；'.join(notices))
    answer='\n'.join(lines)
    return {'answer':answer,'cached':cached,'sources':[{'source_type':'web','tool':'weather','filename':name+'天气','title':name+'天气','url':links[0],'excerpt':answer[:240],'retrieved_at':bundle['retrieved_at'],'location_query':city}]}
