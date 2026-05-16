import os
import discord
from discord.ext import commands, tasks
from dotenv import load_dotenv
import asyncio
import logging
import time
import platform
import sys

# Кастомные настройки WebSocket
import discord.gateway
from discord.gateway import DiscordWebSocket

class CustomWebSocket(DiscordWebSocket):
    async def send_heartbeat(self):
        try:
            await super().send_heartbeat()
        except Exception as e:
            logging.error(f"Heartbeat error: {e}")
            raise

discord.gateway.DiscordWebSocket = CustomWebSocket

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    handlers=[
        logging.FileHandler("bot.log", encoding='utf-8'),
        logging.StreamHandler()
    ]
)

# Загрузка переменных окружения
load_dotenv()

# Настройка интентов
intents = discord.Intents.default()
intents.message_content = True
intents.voice_states = True
intents.members = True

# Оптимизированные настройки бота
bot = commands.Bot(
    command_prefix='!',
    intents=intents,
    max_messages=None,
    chunk_guilds_at_startup=False,
    heartbeat_timeout=30.0,
    activity=discord.Activity(
        type=discord.ActivityType.listening,
        name="музыку 🎵"
    )
)

@tasks.loop(minutes=1)
async def keep_alive():
    """Фоновая задача для поддержания активности"""
    try:
        await bot.change_presence(activity=discord.Game(name=f"на {len(bot.guilds)} серверах"))
        logging.info("Keep-alive: статус обновлен")
    except Exception as e:
        logging.error(f"Keep-alive ошибка: {e}")

@bot.event
async def on_voice_state_update(member, before, after):
    """Обработчик изменения голосового состояния"""
    if member == bot.user and not after.channel:
        # Бот был отключен от голосового канала
        cog = bot.get_cog('Music')
        if cog and before.channel.guild.id in cog.guild_states:
            cog.guild_states[before.channel.guild.id].now_playing = None

@bot.event
async def on_command_error(ctx, error):
    """Обработчик ошибок команд"""
    if isinstance(error, commands.CommandNotFound):
        # Показываем подсказку с похожими командами, если команда не найдена
        available_commands = [cmd.name for cmd in bot.commands] + \
                           [alias for cmd in bot.commands for alias in cmd.aliases]
        user_input = ctx.invoked_with.lower()
        similar = [cmd for cmd in available_commands if cmd.startswith(user_input)]
        
        if similar:
            message = f"❌ Неизвестная команда. Возможно, вы имели в виду: `{', '.join(sorted(set(similar))[:3])}`"
        else:
            message = "❌ Неизвестная команда. Введите `!help` для списка команд."
        
        await ctx.send(message, delete_after=10)
    elif isinstance(error, commands.MissingPermissions):
        await ctx.send("❌ У вас недостаточно прав для выполнения этой команды.", delete_after=10)
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(f"❌ Не хватает аргумента: {error.param.name}. Введите `!help {ctx.command.name}` для справки.", delete_after=10)
    elif isinstance(error, commands.CommandOnCooldown):
        await ctx.send(f"⏳ Эта команда на перезарядке. Попробуйте через {error.retry_after:.1f} секунд.", delete_after=10)
    else:
        logging.error(f"Необработанная ошибка в команде {ctx.command}: {error}")
        await ctx.send("❌ Произошла ошибка при выполнении команды.", delete_after=10)

@bot.event
async def on_message(message):
    """Обработчик сообщений для автодополнения команд"""
    if message.author.bot:
        return
    
    # Обработка автодополнения команд
    if message.content.startswith(bot.command_prefix):
        partial_cmd = message.content[len(bot.command_prefix):].strip().lower()
        
        if partial_cmd:
            all_commands = [cmd.name for cmd in bot.commands] + \
                          [alias for cmd in bot.commands for alias in cmd.aliases]
            
            matches = [cmd for cmd in all_commands if cmd.startswith(partial_cmd)]
            
            if matches and partial_cmd not in all_commands:
                hint = f"Подсказка: {', '.join(sorted(set(matches))[:3])}{'...' if len(matches) > 3 else ''}"
                hint_msg = await message.channel.send(hint)
                await asyncio.sleep(5)
                try:
                    await hint_msg.delete()
                except:
                    pass
    
    # Продолжаем обычную обработку команд
    await bot.process_commands(message)

async def load_extensions():
    """Загружает все коги из папки commands"""
    for filename in os.listdir('./commands'):
        if filename.endswith('.py') and not filename.startswith('_'):
            try:
                await bot.load_extension(f'commands.{filename[:-3]}')
                logging.info(f'Успешно загружен модуль: {filename}')
            except Exception as e:
                logging.error(f'Ошибка загрузки {filename}: {e}')

@bot.event
async def on_ready():
    """Обработчик события запуска бота"""
    logging.info(f'Бот {bot.user.name} успешно запущен!')
    logging.info(f'ID бота: {bot.user.id}')
    logging.info(f'Discord.py версия: {discord.__version__}')
    logging.info(f'Python версия: {platform.python_version()}')
    logging.info('------')
    keep_alive.start()

@bot.command()
async def ping(ctx):
    """Проверка задержки бота"""
    start_msg = time.perf_counter()
    msg = await ctx.send("⏱ Измерение задержек...")
    msg_latency = (time.perf_counter() - start_msg) * 1000
    
    api_latency = bot.latency * 1000
    
    start_edit = time.perf_counter()
    await msg.edit(content="⏱ Измерение завершено...")
    edit_latency = (time.perf_counter() - start_edit) * 1000
    
    await msg.edit(content=(
        f"🏓 Результаты теста:\n"
        f"• Задержка сообщения: {msg_latency:.2f}мс\n"
        f"• Задержка редактирования: {edit_latency:.2f}мс\n"
        f"• Задержка API Discord: {api_latency:.2f}мс"
    ))

async def main():
    """Точка входа для запуска бота"""
    bot.start_time = time.time()
    token = os.getenv('DISCORD_TOKEN')
    if not token:
        logging.critical("DISCORD_TOKEN is not set. Create a local .env file from .env.example.")
        sys.exit(1)

    async with bot:
        try:
            await load_extensions()
            await bot.start(token)
        except Exception as e:
            logging.critical(f"Ошибка запуска бота: {e}")
            sys.exit(1)
        finally:
            logging.info("Бот завершает работу")

if __name__ == '__main__':
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logging.info("Бот остановлен вручную")
    except Exception as e:
        logging.critical(f"Критическая ошибка: {e}")
        sys.exit(1)
