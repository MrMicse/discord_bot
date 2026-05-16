import mysql.connector
from mysql.connector import Error
import discord
from discord.ext import commands
import random
import asyncio
from typing import Dict, Optional
import logging

class EconomyCog(commands.Cog):
    """Система экономики для Discord бота"""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.accounts = {}  # Кэш данных
        self.db_config = {
            'host': 'localhost',
            'user': 'root',  # Замените на вашего пользователя
            'password': '',  # Замените на ваш пароль
            'database': 'discord_bot',
            'autocommit': True
        }
        self.logger = logging.getLogger(__name__)
        
        # Настройки экономики
        self.work_cooldown = 3600  # 1 час в секундах
        self.daily_amount = 100
        self.work_min = 50
        self.work_max = 150
        self.donate_interest = 0.01  # 1% ежедневно
        
        # Инициализация таблицы в БД
        asyncio.create_task(self.initialize_database())
        
    async def initialize_database(self):
        """Инициализирует таблицу в базе данных"""
        connection = None
        try:
            connection = await self.get_db_connection()
            cursor = connection.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS economy (
                    user_id BIGINT PRIMARY KEY,
                    wallet INT NOT NULL DEFAULT 0,
                    donate INT NOT NULL DEFAULT 0
                )
            """)
            connection.commit()
        except Error as e:
            self.logger.error(f"Ошибка при инициализации БД: {e}")
        finally:
            if connection and connection.is_connected():
                connection.close()

    async def get_db_connection(self):
        """Создает соединение с БД"""
        try:
            connection = mysql.connector.connect(**self.db_config)
            return connection
        except Error as e:
            self.logger.error(f"Ошибка подключения к БД: {e}")
            return None

    async def get_account(self, user_id: int) -> Dict[str, int]:
        """Получает или создает аккаунт пользователя"""
        if user_id not in self.accounts:
            # Проверяем в БД
            connection = None
            try:
                connection = await self.get_db_connection()
                cursor = connection.cursor(dictionary=True)
                cursor.execute("SELECT * FROM economy WHERE user_id = %s", (user_id,))
                account = cursor.fetchone()
                
                if account:
                    self.accounts[user_id] = {
                        "wallet": account["wallet"],
                        "donate": account["donate"]
                    }
                else:
                    # Создаем новый аккаунт
                    cursor.execute(
                        "INSERT INTO economy (user_id, wallet, donate) VALUES (%s, %s, %s)",
                        (user_id, 0, 0)
                    )
                    connection.commit()
                    self.accounts[user_id] = {"wallet": 0, "donate": 0}
                    
            except Error as e:
                self.logger.error(f"Ошибка при работе с БД: {e}")
                self.accounts[user_id] = {"wallet": 0, "donate": 0}
            finally:
                if connection and connection.is_connected():
                    connection.close()
                    
        return self.accounts[user_id]
    
    async def refresh_account(self, user_id: int):
        """Принудительно обновляет данные аккаунта из БД"""
        connection = None
        try:
            connection = await self.get_db_connection()
            cursor = connection.cursor(dictionary=True)
            cursor.execute("SELECT * FROM economy WHERE user_id = %s", (user_id,))
            account = cursor.fetchone()
            
            if account:
                self.accounts[user_id] = {
                    "wallet": account["wallet"],
                    "donate": account["donate"]
                }
            else:
                cursor.execute(
                    "INSERT INTO economy (user_id, wallet, donate) VALUES (%s, %s, %s)",
                    (user_id, 0, 0)
                )
                connection.commit()
                self.accounts[user_id] = {"wallet": 0, "donate": 0}
        except Error as e:
            self.logger.error(f"Ошибка при обновлении аккаунта: {e}")
        finally:
            if connection and connection.is_connected():
                connection.close()

    async def save_account(self, user_id: int):
        """Сохраняет аккаунт в БД"""
        if user_id in self.accounts:
            connection = None
            try:
                connection = await self.get_db_connection()
                cursor = connection.cursor()
                cursor.execute(
                    "UPDATE economy SET wallet = %s, donate = %s WHERE user_id = %s",
                    (self.accounts[user_id]["wallet"], self.accounts[user_id]["donate"], user_id)
                )
                connection.commit()
            except Error as e:
                self.logger.error(f"Ошибка при сохранении в БД: {e}")
            finally:
                if connection and connection.is_connected():
                    connection.close()
    
    async def create_account_embed(self, ctx: commands.Context, user: Optional[discord.User] = None) -> discord.Embed:
        """Создает Embed с информацией о балансе"""
        user = user or ctx.author
        account = await self.get_account(user.id)
        
        embed = discord.Embed(
            title=f"💰 Баланс {user.display_name}",
            color=discord.Color.gold()
        )
        embed.add_field(name="Игровая валюта", value=f"{account['wallet']} монет", inline=True)
        embed.add_field(name="Донат валюта", value=f"{account['donate']} 💎", inline=True)
        embed.add_field(name="Всего", value=f"{account['wallet']} монет + {account['donate']} 💎", inline=False)
        
        return embed
    
# -----------------------------БД-------------------------------------------
    @commands.command(name="dbcheck")
    @commands.has_permissions(administrator=True)  # Только владелец бота
    async def db_check(self, ctx: commands.Context):
        """Проверка подключения к БД (только для владельца)"""
        try:
            connection = await self.get_db_connection()
            if connection and connection.is_connected():
                await ctx.send("✅ Подключение к БД работает")
                connection.close()
            else:
                await ctx.send("❌ Не удалось подключиться к БД")
        except Exception as e:
            await ctx.send(f"❌ Ошибка подключения: {e}")
        
    @commands.command(name="refresh")
    @commands.has_permissions(administrator=True)
    async def refresh(self, ctx: commands.Context):
        """Принудительно обновляет данные из БД (только для владельца)"""
        await self.refresh_account(ctx.author.id)
        await ctx.send("✅ Данные обновлены из БД")
# -----------------------------------------------------------------------------

    @commands.command(name="balance", aliases=["bal"])
    async def balance(self, ctx: commands.Context, user: Optional[discord.User] = None):
        """Показывает баланс пользователя"""
        embed = await self.create_account_embed(ctx, user)
        await ctx.send(embed=embed)
        
    @commands.command(name="work")
    @commands.cooldown(1, 3600, commands.BucketType.user)
    async def work(self, ctx: commands.Context):
        """Заработать деньги (доступно раз в час)"""
        amount = random.randint(self.work_min, self.work_max)
        account = await self.get_account(ctx.author.id)
        account["wallet"] += amount
        await self.save_account(ctx.author.id)
        
        embed = discord.Embed(
            title="💼 Работа",
            description=f"Вы заработали {amount} монет!",
            color=discord.Color.green()
        )
        embed.set_footer(text=f"Следующая работа доступна через {self.work_cooldown//3600} часов")
        await ctx.send(embed=embed)
        
    @commands.command(name="daily")
    @commands.cooldown(1, 86400, commands.BucketType.user)  # 24 часа
    async def daily(self, ctx: commands.Context):
        """Ежедневная награда"""
        account = await self.get_account(ctx.author.id)
        account["wallet"] += self.daily_amount
        await self.save_account(ctx.author.id)
        
        embed = discord.Embed(
            title="🎁 Ежедневная награда",
            description=f"Вы получили {self.daily_amount} монет!",
            color=discord.Color.blue()
        )
        await ctx.send(embed=embed)
        
    @commands.command(name="transfer", aliases=["send"])
    async def transfer(self, ctx: commands.Context, user: discord.User, amount: int, currency: str = "wallet"):
        """Перевести деньги другому пользователю"""
        if user.bot:
            return await ctx.send("❌ Нельзя переводить деньги ботам!")
            
        if user == ctx.author:
            return await ctx.send("❌ Нельзя переводить деньги самому себе!")
            
        if amount <= 0:
            return await ctx.send("❌ Сумма должна быть положительной!")
            
        sender_account = await self.get_account(ctx.author.id)
        receiver_account = await self.get_account(user.id)
        
        if currency.lower() == "donate":
            if amount > sender_account["donate"]:
                return await ctx.send("❌ У вас недостаточно донат валюты!")
                
            sender_account["donate"] -= amount
            receiver_account["donate"] += amount
            currency_name = "донат валюты"
            emoji = "💎"
        else:
            if amount > sender_account["wallet"]:
                return await ctx.send("❌ У вас недостаточно игровой валюты!")
                
            sender_account["wallet"] -= amount
            receiver_account["wallet"] += amount
            currency_name = "игровой валюты"
            emoji = "💰"
            
        await self.save_account(ctx.author.id)
        await self.save_account(user.id)
        
        embed = discord.Embed(
            title=f"{emoji} Перевод",
            description=f"Вы перевели {amount} {currency_name} пользователю {user.display_name}!",
            color=discord.Color.green()
        )
        await ctx.send(embed=embed)
        
        # Уведомление получателю
        try:
            embed = discord.Embed(
                title=f"{emoji} Вам перевели {currency_name}!",
                description=f"{ctx.author.display_name} перевел вам {amount} {currency_name}!",
                color=discord.Color.green()
            )
            await user.send(embed=embed)
        except discord.Forbidden:
            pass  # У пользователя закрыты ЛС
            
    @commands.command(name="slots")
    async def slots(self, ctx: commands.Context, bet: int):
        """Играть в слоты"""
        try:
            if bet <= 0:
                return await ctx.send("❌ Ставка должна быть положительной!")
                
            account = await self.get_account(ctx.author.id)
            
            if bet > account["wallet"]:
                return await ctx.send("❌ У вас недостаточно игровой валюты для такой ставки!")
                
            account["wallet"] -= bet
            
            # Генерация слотов
            emojis = ["🍒", "🍋", "🍊", "🍇", "🍉", "7️⃣"]
            slots = [random.choice(emojis) for _ in range(3)]
            
            # Определение выигрыша
            if slots[0] == slots[1] == slots[2]:
                if slots[0] == "7️⃣":
                    multiplier = 10
                else:
                    multiplier = 5
            elif slots[0] == slots[1] or slots[0] == slots[2] or slots[1] == slots[2]:
                multiplier = 2
            else:
                multiplier = 0
                
            win = bet * multiplier
            if win > 0:
                account["wallet"] += win
                
            await self.save_account(ctx.author.id)
            
            # Создание Embed
            embed = discord.Embed(title="🎰 Слоты", color=discord.Color.purple())
            embed.add_field(name="Результат", value=" | ".join(slots), inline=False)
            
            if win > 0:
                embed.add_field(name="Поздравляем!", value=f"Вы выиграли {win} монет!", inline=False)
                embed.color = discord.Color.green()
            else:
                embed.add_field(name="Увы...", value="Вы ничего не выиграли.", inline=False)
                embed.color = discord.Color.red()
                
            await ctx.send(embed=embed)
        except Exception as e:
            self.logger.error(f"Ошибка в слотах: {e}")
            await ctx.send("❌ Произошла ошибка при выполнении команды.")
        
    @commands.command(name="leaderboard", aliases=["lb"])
    async def leaderboard(self, ctx: commands.Context):
        """Топ 10 самых богатых пользователей"""
        connection = None
        try:
            connection = await self.get_db_connection()
            cursor = connection.cursor(dictionary=True)
            cursor.execute("""
                SELECT user_id, wallet, donate 
                FROM economy 
                ORDER BY wallet DESC 
                LIMIT 10
            """)
            top_users = cursor.fetchall()
            
            embed = discord.Embed(
                title="🏆 Топ 10 самых богатых пользователей (по игровой валюте)",
                color=discord.Color.gold()
            )
            
            for i, account in enumerate(top_users, 1):
                try:
                    user = await self.bot.fetch_user(account["user_id"])
                    name = user.display_name
                except:
                    name = f"Неизвестный пользователь ({account['user_id']})"
                    
                embed.add_field(
                    name=f"{i}. {name}",
                    value=f"{account['wallet']} монет | {account['donate']} 💎",
                    inline=False
                )
                
            await ctx.send(embed=embed)
            
        except Error as e:
            self.logger.error(f"Ошибка при получении лидерборда: {e}")
            await ctx.send("❌ Произошла ошибка при получении данных.")
        finally:
            if connection and connection.is_connected():
                connection.close()

async def setup(bot: commands.Bot) -> None:
    """Настройка кога"""
    await bot.add_cog(EconomyCog(bot))