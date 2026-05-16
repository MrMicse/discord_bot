import discord
from discord.ext import commands
import yt_dlp
import asyncio
from collections import deque
from urllib.parse import urlparse
import re
import time
import random
import logging

# Улучшенные настройки для yt-dlp с поддержкой множественных источников
ytdl_format_options = {
    'format': 'bestaudio/best',
    'outtmpl': '%(extractor)s-%(id)s-%(title)s.%(ext)s',
    'restrictfilenames': True,
    'noplaylist': True,
    'nocheckcertificate': True,
    'ignoreerrors': True,
    'logtostderr': False,
    'quiet': True,
    'no_warnings': True,
    'default_search': 'auto',
    'source_address': '0.0.0.0',
    'retries': 3,
    'fragment_retries': 3,
    'skip_unavailable_fragments': True,
    'extract_flat': False,
    'socket_timeout': 30,
    'http_chunk_size': 10485760,
    # Поддержка множественных источников
    'extractors': [
        'youtube',
        'soundcloud',
        'bandcamp',
        'vimeo',
        'twitch',
        'facebook',
        'tiktok',
        'dailymotion',
        'nicovideo'
    ]
}

ffmpeg_options = {
    'options': '-vn',
    'before_options': '-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5'
}

ytdl = yt_dlp.YoutubeDL(ytdl_format_options)

class YTDLSource(discord.PCMVolumeTransformer):
    def __init__(self, source, *, data, volume=0.5):
        super().__init__(source, volume)
        self.data = data
        self.title = data.get('title', "Неизвестный трек")
        self.url = data.get('webpage_url', "")
        self.duration = data.get('duration', 0)
        self.thumbnail = data.get('thumbnail', "")
        self.requester = None
        self.source = data.get('extractor', "unknown")

    @classmethod
    async def from_url(cls, url, *, loop=None, stream=False):
        loop = loop or asyncio.get_event_loop()
        max_retries = 3
        retry_delay = 2
        
        for attempt in range(max_retries):
            try:
                data = await loop.run_in_executor(None, lambda: ytdl.extract_info(url, download=not stream))
                
                if not data:
                    raise Exception("Не удалось получить данные о треке")
                    
                if 'entries' in data:
                    if not data['entries']:
                        raise Exception("Не найдено видео по запросу")
                    data = data['entries'][0]
                
                if 'url' in data:
                    filename = data['url']
                else:
                    filename = await loop.run_in_executor(None, lambda: ytdl.prepare_filename(data))
                
                return cls(discord.FFmpegPCMAudio(filename, **ffmpeg_options), data=data)
            
            except Exception as e:
                if attempt == max_retries - 1:
                    raise Exception(f"Ошибка при обработке URL после {max_retries} попыток: {str(e)}")
                
                await asyncio.sleep(retry_delay * (attempt + 1))
                continue

class Music(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.queues = {}
        self.now_playing = {}
        self.history = {}
        self.inactivity_tasks = {}
        self.guild_states = {}
        self.search_providers = [
            'ytsearch',
            'scsearch',  # SoundCloud
            'bandcampsearch',
            'ytmsearch'  # YouTube Music
        ]

    def get_queue(self, guild_id):
        if guild_id not in self.queues:
            self.queues[guild_id] = deque()
        return self.queues[guild_id]

    def get_history(self, guild_id):
        if guild_id not in self.history:
            self.history[guild_id] = deque(maxlen=10)
        return self.history[guild_id]
    
    def is_valid_url(self, url):
        try:
            result = urlparse(url)
            return all([result.scheme, result.netloc])
        except ValueError:
            return False

    async def search_music(self, query):
        """Поиск музыки по всем доступным источникам"""
        results = []
        
        for provider in self.search_providers:
            try:
                search_query = f"{provider}:{query}"
                data = await asyncio.get_event_loop().run_in_executor(
                    None, lambda: ytdl.extract_info(search_query, download=False)
                )
                
                if data and 'entries' in data:
                    for entry in data['entries']:
                        if entry and isinstance(entry, dict):
                            results.append({
                                'title': entry.get('title', 'Unknown'),
                                'url': entry.get('webpage_url', ''),
                                'duration': entry.get('duration', 0),
                                'source': entry.get('extractor', 'unknown'),
                                'thumbnail': entry.get('thumbnail', '')
                            })
                            if len(results) >= 5:  # Ограничиваем количество результатов
                                break
                
            except Exception as e:
                logging.error(f"Ошибка поиска в {provider}: {e}")
                continue
        
        # Сортируем результаты по релевантности (простая эвристика)
        results.sort(key=lambda x: (
            -self.calculate_relevance(x['title'], query),
            x['duration'] > 0  # Предпочитаем треки с известной длительностью
        ))
        
        return results[:3]  # Возвращаем топ-3 результата

    def calculate_relevance(self, title, query):
        """Вычисляет релевантность результата поиска"""
        title_lower = title.lower()
        query_lower = query.lower()
        
        # Простая эвристика для оценки релевантности
        score = 0
        
        # Полное совпадение
        if title_lower == query_lower:
            score += 100
        
        # Все слова запроса присутствуют в названии
        query_words = query_lower.split()
        if all(word in title_lower for word in query_words):
            score += 50
        
        # Частичные совпадения
        for word in query_words:
            if word in title_lower:
                score += 10
        
        # Длина трека (предпочитаем треки нормальной длины)
        if 'live' in title_lower or 'cover' in title_lower:
            score -= 5
        
        return score

    async def start_inactivity_timer(self, ctx):
        """Запускает таймер отключения при бездействии"""
        guild_id = ctx.guild.id
        
        if guild_id in self.inactivity_tasks:
            self.inactivity_tasks[guild_id].cancel()
        
        self.inactivity_tasks[guild_id] = asyncio.create_task(self._inactivity_check(ctx))

    async def _inactivity_check(self, ctx):
        """Проверяет бездействие и отключает бота если нужно"""
        await asyncio.sleep(300)
        
        if (ctx.voice_client and ctx.voice_client.is_connected() and 
            not ctx.voice_client.is_playing() and 
            not ctx.voice_client.is_paused()):
            
            self.now_playing.pop(ctx.guild.id, None)
            await ctx.voice_client.disconnect()
            await ctx.send("🚪 Бот бездействовал, отключаюсь...")
            self.inactivity_tasks.pop(ctx.guild.id, None)

    async def play_next(self, ctx, error=None):
        if error:
            print(f"Ошибка воспроизведения: {error}")
        
        if not ctx.voice_client or not ctx.voice_client.is_connected():
            return

        queue = self.get_queue(ctx.guild.id)
        if queue:
            try:
                player = queue.popleft()
                self.now_playing[ctx.guild.id] = player
                
                def after_play(error):
                    if error:
                        print(f"Ошибка: {error}")
                    asyncio.run_coroutine_threadsafe(self.play_next(ctx, error), self.bot.loop)
                
                ctx.voice_client.play(player, after=after_play)
                
                embed = discord.Embed(
                    title="🎶 Сейчас играет",
                    description=f"**{player.title}**",
                    color=discord.Color.blue()
                )
                embed.add_field(name="Источник", value=player.source, inline=True)
                
                if player.requester:
                    embed.set_footer(text=f"Запросил: {player.requester.display_name}")
                
                await ctx.send(embed=embed)
                self.get_history(ctx.guild.id).appendleft(player)
                await self.start_inactivity_timer(ctx)
                
            except Exception as e:
                print(f"Ошибка при воспроизведении следующего трека: {e}")
                await self.play_next(ctx)
        else:
            self.now_playing.pop(ctx.guild.id, None)
            await self.start_inactivity_timer(ctx)

    @commands.command(name='play', aliases=['p'])
    async def play(self, ctx, *, query):
        """Воспроизводит музыку по ссылке или названию из всех источников"""
        if not ctx.author.voice:
            return await ctx.send("❌ Вы не подключены к голосовому каналу!")

        try:
            async with ctx.typing():
                # Подключение к голосовому каналу
                if ctx.voice_client is None:
                    await ctx.author.voice.channel.connect()
                elif ctx.voice_client.channel != ctx.author.voice.channel:
                    await ctx.voice_client.move_to(ctx.author.voice.channel)

                # Если запрос не URL, ищем по всем источникам
                if not self.is_valid_url(query):
                    # Показываем поиск
                    search_msg = await ctx.send("🔍 Ищу музыку по всем источникам...")
                    
                    # Ищем треки
                    search_results = await self.search_music(query)
                    
                    if not search_results:
                        await search_msg.delete()
                        return await ctx.send("❌ Не найдено подходящих треков.")
                    
                    # Создаем embed с результатами поиска
                    embed = discord.Embed(
                        title="🎵 Результаты поиска",
                        description="Выберите трек для воспроизведения:",
                        color=discord.Color.gold()
                    )
                    
                    for i, result in enumerate(search_results, 1):
                        duration = ""
                        if result['duration'] > 0:
                            minutes, seconds = divmod(result['duration'], 60)
                            duration = f"{minutes}:{seconds:02d}"
                        
                        embed.add_field(
                            name=f"{i}. {result['title'][:50]}...",
                            value=f"Источник: {result['source']} | Длительность: {duration or 'неизвестно'}",
                            inline=False
                        )
                    
                    embed.set_footer(text="Введите номер трека (1-3) или 'cancel' для отмены")
                    await search_msg.delete()
                    search_msg = await ctx.send(embed=embed)
                    
                    # Ждем выбор пользователя
                    def check(m):
                        return m.author == ctx.author and m.channel == ctx.channel and m.content.lower() in ['1', '2', '3', 'cancel']
                    
                    try:
                        choice_msg = await self.bot.wait_for('message', timeout=30.0, check=check)
                        choice = choice_msg.content.lower()
                        
                        if choice == 'cancel':
                            await search_msg.delete()
                            await choice_msg.delete()
                            return await ctx.send("❌ Поиск отменен.")
                        
                        selected = search_results[int(choice) - 1]
                        query = selected['url']
                        
                        await search_msg.delete()
                        await choice_msg.delete()
                        
                    except asyncio.TimeoutError:
                        await search_msg.delete()
                        return await ctx.send("⏰ Время выбора истекло.")
                
                # Загружаем и воспроизводим трек
                player = await YTDLSource.from_url(query, loop=self.bot.loop, stream=True)
                player.requester = ctx.author

                queue = self.get_queue(ctx.guild.id)
                
                if ctx.voice_client.is_playing() or ctx.voice_client.is_paused():
                    queue.append(player)
                    embed = discord.Embed(
                        title="📝 Добавлено в очередь",
                        description=f"**{player.title}**",
                        color=discord.Color.green()
                    )
                    embed.add_field(name="Источник", value=player.source, inline=True)
                    embed.set_footer(text=f"Позиция в очереди: {len(queue)}")
                    return await ctx.send(embed=embed)

                self.now_playing[ctx.guild.id] = player
                
                def after_play(error):
                    if error:
                        print(f"Ошибка: {error}")
                    asyncio.run_coroutine_threadsafe(self.play_next(ctx, error), self.bot.loop)
                
                ctx.voice_client.play(player, after=after_play)
                
                embed = discord.Embed(
                    title="🎶 Сейчас играет",
                    description=f"**{player.title}**",
                    color=discord.Color.blue()
                )
                embed.add_field(name="Источник", value=player.source, inline=True)
                embed.set_footer(text=f"Запросил: {ctx.author.display_name}")
                
                await ctx.send(embed=embed)
                self.get_history(ctx.guild.id).appendleft(player)
                await self.start_inactivity_timer(ctx)

        except Exception as e:
            error_msg = str(e)
            if "10054" in error_msg or "Удаленный хост" in error_msg:
                await ctx.send("❌ Проблемы с подключением. Попробуйте позже или используйте другую ссылку.")
            else:
                await ctx.send(f"❌ Произошла ошибка: {error_msg}")

    @commands.command(name='nowplaying', aliases=['np', 'current'])
    async def now_playing(self, ctx):
        """Показывает информацию о текущем треке"""
        if ctx.guild.id not in self.now_playing or not ctx.voice_client or not ctx.voice_client.is_playing():
            return await ctx.send("❌ Сейчас ничего не играет.")

        player = self.now_playing[ctx.guild.id]
        
        # Форматируем длительность трека
        duration = ""
        if player.duration > 0:
            minutes, seconds = divmod(player.duration, 60)
            hours, minutes = divmod(minutes, 60)
            if hours > 0:
                duration = f"{hours}:{minutes:02d}:{seconds:02d}"
            else:
                duration = f"{minutes}:{seconds:02d}"

        embed = discord.Embed(
            title="🎵 Сейчас играет",
            description=f"**{player.title}**",
            color=discord.Color.blue()
        )
        
        if duration:
            embed.add_field(name="Длительность", value=duration, inline=True)
        
        embed.add_field(name="Источник", value=player.source, inline=True)
        
        if player.requester:
            embed.set_footer(text=f"Запросил: {player.requester.display_name}")
        
        await ctx.send(embed=embed)

    # Остальные команды остаются без изменений...
    @commands.command(name='queue', aliases=['q'])
    async def queue(self, ctx):
        """Показывает текущую очередь"""
        queue = self.get_queue(ctx.guild.id)
        
        if not queue and not (ctx.voice_client and ctx.voice_client.is_playing()):
            return await ctx.send("❌ Очередь пуста.")
        
        embed = discord.Embed(title="📋 Очередь воспроизведения", color=discord.Color.gold())
        
        # Текущий трек
        if ctx.voice_client and ctx.voice_client.is_playing():
            current = self.now_playing.get(ctx.guild.id)
            if current:
                embed.add_field(
                    name="🎶 Сейчас играет",
                    value=f"**{current.title}**\n*Источник: {current.source}*\n*Запросил: {current.requester.display_name if current.requester else 'Неизвестно'}*",
                    inline=False
                )
        
        # Следующие треки в очереди
        if queue:
            queue_list = []
            for i, track in enumerate(queue[:10], 1):
                queue_list.append(f"{i}. **{track.title}**\n   *{track.source} | {track.requester.display_name if track.requester else 'Неизвестно'}*")
            
            embed.add_field(
                name=f"📝 Следующие ({len(queue)} треков)",
                value="\n".join(queue_list) if queue_list else "Очередь пуста",
                inline=False
            )
        else:
            embed.add_field(name="📝 Следующие", value="Очередь пуста", inline=False)
        
        await ctx.send(embed=embed)

    @commands.command(name='skip', aliases=['s'])
    async def skip(self, ctx):
        """Пропускает текущий трек"""
        if not ctx.voice_client or not ctx.voice_client.is_playing():
            return await ctx.send("❌ Сейчас ничего не играет.")
        
        ctx.voice_client.stop()
        await ctx.send("⏭ Трек пропущен.")

    @commands.command(name='pause')
    async def pause(self, ctx):
        """Приостанавливает воспроизведение"""
        if not ctx.voice_client or not ctx.voice_client.is_playing():
            return await ctx.send("❌ Сейчас ничего не играет.")
        
        if ctx.voice_client.is_paused():
            return await ctx.send("❌ Воспроизведение уже приостановлено.")
        
        ctx.voice_client.pause()
        await ctx.send("⏸ Воспроизведение приостановлено.")

    @commands.command(name='resume')
    async def resume(self, ctx):
        """Возобновляет воспроизведение"""
        if not ctx.voice_client or not ctx.voice_client.is_paused():
            return await ctx.send("❌ Воспроизведение не приостановлено.")
        
        ctx.voice_client.resume()
        await ctx.send("▶ Воспроизведение возобновлено.")

    @commands.command(name='stop')
    async def stop(self, ctx):
        """Останавливает воспроизведение и очищает очередь"""
        if not ctx.voice_client:
            return await ctx.send("❌ Бот не подключен к голосовому каналу.")
        
        self.get_queue(ctx.guild.id).clear()
        self.now_playing.pop(ctx.guild.id, None)
        ctx.voice_client.stop()
        await ctx.send("⏹ Воспроизведение остановлено, очередь очищена.")

    @commands.command(name='disconnect', aliases=['dc', 'leave'])
    async def disconnect(self, ctx):
        """Отключает бота от голосового канала"""
        if not ctx.voice_client:
            return await ctx.send("❌ Бот не подключен к голосовому каналу.")
        
        self.get_queue(ctx.guild.id).clear()
        self.now_playing.pop(ctx.guild.id, None)
        await ctx.voice_client.disconnect()
        await ctx.send("🚪 Бот отключен от голосового канала.")

    @commands.command(name='volume', aliases=['vol'])
    async def volume(self, ctx, volume: int = None):
        """Изменяет громкость (0-100)"""
        if not ctx.voice_client or not ctx.voice_client.source:
            return await ctx.send("❌ Сейчас ничего не играет.")
        
        if volume is None:
            return await ctx.send(f"🔊 Текущая громкость: {int(ctx.voice_client.source.volume * 100)}%")
        
        if not 0 <= volume <= 100:
            return await ctx.send("❌ Громкость должна быть от 0 до 100.")
        
        ctx.voice_client.source.volume = volume / 100
        await ctx.send(f"🔊 Громкость установлена на {volume}%")

    @commands.command(name='history')
    async def history(self, ctx):
        """Показывает историю проигранных треков"""
        history = self.get_history(ctx.guild.id)
        
        if not history:
            return await ctx.send("❌ История пуста.")
        
        embed = discord.Embed(title="📜 История воспроизведения", color=discord.Color.purple())
        
        history_list = []
        for i, track in enumerate(list(history)[:5], 1):
            history_list.append(f"{i}. **{track.title}**\n   *{track.source} | {track.requester.display_name if track.requester else 'Неизвестно'}*")
        
        embed.description = "\n".join(history_list)
        await ctx.send(embed=embed)

    @commands.command(name='shuffle')
    async def shuffle(self, ctx):
        """Перемешивает очередь"""
        queue = self.get_queue(ctx.guild.id)
        
        if len(queue) < 2:
            return await ctx.send("❌ В очереди недостаточно треков для перемешивания.")
        
        queue_list = list(queue)
        random.shuffle(queue_list)
        self.queues[ctx.guild.id] = deque(queue_list)
        await ctx.send("🔀 Очередь перемешана.")

    @commands.command(name='clear')
    async def clear_queue(self, ctx):
        """Очищает очередь"""
        queue = self.get_queue(ctx.guild.id)
        
        if not queue:
            return await ctx.send("❌ Очередь уже пуста.")
        
        queue.clear()
        await ctx.send("🗑 Очередь очищена.")

    @commands.command(name='remove')
    async def remove(self, ctx, index: int):
        """Удаляет трек из очереди по номеру"""
        queue = self.get_queue(ctx.guild.id)
        
        if not queue:
            return await ctx.send("❌ Очередь пуста.")
        
        if index < 1 or index > len(queue):
            return await ctx.send(f"❌ Неверный номер. Доступные номера: 1-{len(queue)}")
        
        removed = list(queue)[index - 1]
        del list(queue)[index - 1]
        await ctx.send(f"🗑 Удален трек: **{removed.title}**")

    @play.before_invoke
    async def ensure_voice(self, ctx):
        if ctx.voice_client is None:
            if ctx.author.voice:
                await ctx.author.voice.channel.connect()
            else:
                await ctx.send("❌ Вы не подключены к голосовому каналу!")
                raise commands.CommandError("Author not connected to a voice channel.")

async def setup(bot):
    await bot.add_cog(Music(bot))