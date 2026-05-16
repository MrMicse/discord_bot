# commands/admin.py
import discord
from discord.ext import commands
from discord.ui import Button, View
from typing import Optional
import logging
import asyncio

class AdminPanelView(View):
    """Интерактивная панель администратора"""
    
    def __init__(self, bot: commands.Bot, timeout=180):
        super().__init__(timeout=timeout)
        self.bot = bot
        self.logger = logging.getLogger(__name__)
        
        # Создаем кнопки
        self.add_item(Button(style=discord.ButtonStyle.green, label="Баланс сервера", custom_id="server_balance"))
        self.add_item(Button(style=discord.ButtonStyle.blurple, label="Проверка БД", custom_id="db_check"))
        self.add_item(Button(style=discord.ButtonStyle.red, label="Экстренный сброс", custom_id="emergency_reset", row=1))
        self.add_item(Button(style=discord.ButtonStyle.grey, label="Обновить данные", custom_id="refresh_data", row=1))
    
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        """Проверка прав администратора"""
        return interaction.user.guild_permissions.administrator
    
    async def on_timeout(self):
        """Очистка при таймауте"""
        for item in self.children:
            item.disabled = True
        try:
            await self.message.edit(view=self)
        except:
            pass
    
    async def on_error(self, interaction: discord.Interaction, error: Exception, item):
        self.logger.error(f"Ошибка в админ-панели: {error}")
        await interaction.response.send_message("❌ Произошла ошибка!", ephemeral=True)

class AdminCog(commands.Cog):
    """Расширенная админ-панель с интерактивными элементами"""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.logger = logging.getLogger(__name__)
        self.panel_message_ids = set()
        
    async def cog_check(self, ctx: commands.Context) -> bool:
        """Проверка прав администратора"""
        return ctx.author.guild_permissions.administrator
    
    @commands.command(name="admin")
    async def admin_panel(self, ctx: commands.Context):
        """Открывает интерактивную админ-панель"""
        embed = discord.Embed(
            title="🛠 Административная панель",
            description="Используйте кнопки ниже для управления экономикой сервера",
            color=discord.Color.blue()
        )
        embed.add_field(name="Доступные действия", value="• Управление балансами\n• Проверка состояния системы\n• Обновление данных\n• Экстренные действия", inline=False)
        
        view = AdminPanelView(self.bot)
        message = await ctx.send(embed=embed, view=view)
        view.message = message
        self.panel_message_ids.add(message.id)
    
    @commands.Cog.listener()
    async def on_interaction(self, interaction: discord.Interaction):
        """Обработчик взаимодействий с кнопками"""
        if not interaction.type == discord.InteractionType.component:
            return
            
        try:
            if interaction.data['custom_id'] == 'server_balance':
                await self.handle_server_balance(interaction)
            elif interaction.data['custom_id'] == 'db_check':
                await self.handle_db_check(interaction)
            elif interaction.data['custom_id'] == 'emergency_reset':
                await self.handle_emergency_reset(interaction)
            elif interaction.data['custom_id'] == 'refresh_data':
                await self.handle_refresh_data(interaction)
        except Exception as e:
            self.logger.error(f"Ошибка обработки взаимодействия: {e}")
            await interaction.response.send_message("❌ Произошла ошибка!", ephemeral=True)
    
    async def handle_server_balance(self, interaction: discord.Interaction):
        """Обработчик кнопки баланса сервера"""
        economy_cog = self.bot.get_cog("EconomyCog")
        if not economy_cog:
            await interaction.response.send_message("❌ Экономическая система не загружена!", ephemeral=True)
            return
            
        # Получаем общий баланс сервера
        total_wallet = 0
        total_donate = 0
        member_count = 0
        
        for member in interaction.guild.members:
            if not member.bot:
                account = await economy_cog.get_account(member.id)
                total_wallet += account["wallet"]
                total_donate += account["donate"]
                member_count += 1
        
        embed = discord.Embed(
            title="💰 Баланс сервера",
            description=f"Общий баланс для {member_count} участников",
            color=discord.Color.gold()
        )
        embed.add_field(name="Игровая валюта", value=f"{total_wallet} монет", inline=True)
        embed.add_field(name="Донат валюта", value=f"{total_donate} 💎", inline=True)
        embed.add_field(name="Средний баланс", value=f"{total_wallet//member_count} монет/чел", inline=False)
        
        await interaction.response.send_message(embed=embed, ephemeral=True)
    
    async def handle_db_check(self, interaction: discord.Interaction):
        """Обработчик кнопки проверки БД"""
        economy_cog = self.bot.get_cog("EconomyCog")
        if not economy_cog:
            await interaction.response.send_message("❌ Экономическая система не загружена!", ephemeral=True)
            return
            
        try:
            connection = await economy_cog.get_db_connection()
            if connection and connection.is_connected():
                cursor = connection.cursor()
                cursor.execute("SELECT COUNT(*) FROM economy")
                count = cursor.fetchone()[0]
                connection.close()
                
                embed = discord.Embed(
                    title="✅ Проверка БД",
                    description=f"База данных работает нормально\nЗаписей в базе: {count}",
                    color=discord.Color.green()
                )
                await interaction.response.send_message(embed=embed, ephemeral=True)
            else:
                await interaction.response.send_message("❌ Не удалось подключиться к БД", ephemeral=True)
        except Exception as e:
            self.logger.error(f"Ошибка проверки БД: {e}")
            await interaction.response.send_message(f"❌ Ошибка подключения: {str(e)[:200]}", ephemeral=True)
    
    async def handle_emergency_reset(self, interaction: discord.Interaction):
        """Обработчик кнопки экстренного сброса"""
        confirm_view = View(timeout=30)
        confirm_button = Button(style=discord.ButtonStyle.red, label="Подтвердить сброс")
        
        async def confirm_callback(interaction: discord.Interaction):
            economy_cog = self.bot.get_cog("EconomyCog")
            if not economy_cog:
                await interaction.response.send_message("❌ Экономическая система не загружена!", ephemeral=True)
                return
                
            try:
                # Сброс всех балансов на сервере
                for member in interaction.guild.members:
                    if not member.bot:
                        account = await economy_cog.get_account(member.id)
                        account["wallet"] = 0
                        account["donate"] = 0
                        await economy_cog.save_account(member.id)
                
                embed = discord.Embed(
                    title="🛠 Экстренный сброс",
                    description="Все балансы на сервере были сброшены!",
                    color=discord.Color.red()
                )
                await interaction.response.send_message(embed=embed)
            except Exception as e:
                self.logger.error(f"Ошибка экстренного сброса: {e}")
                await interaction.response.send_message("❌ Произошла ошибка при сбросе!", ephemeral=True)
        
        confirm_button.callback = confirm_callback
        confirm_view.add_item(confirm_button)
        
        embed = discord.Embed(
            title="⚠️ Подтверждение",
            description="Вы уверены, что хотите сбросить ВСЕ балансы на сервере? Это действие нельзя отменить!",
            color=discord.Color.red()
        )
        await interaction.response.send_message(embed=embed, view=confirm_view, ephemeral=True)
    
    async def handle_refresh_data(self, interaction: discord.Interaction):
        """Обработчик кнопки обновления данных"""
        economy_cog = self.bot.get_cog("EconomyCog")
        if not economy_cog:
            await interaction.response.send_message("❌ Экономическая система не загружена!", ephemeral=True)
            return
            
        try:
            # Обновляем данные для всех участников сервера
            for member in interaction.guild.members:
                if not member.bot:
                    await economy_cog.refresh_account(member.id)
            
            await interaction.response.send_message("✅ Данные всех участников обновлены из БД", ephemeral=True)
        except Exception as e:
            self.logger.error(f"Ошибка обновления данных: {e}")
            await interaction.response.send_message("❌ Произошла ошибка при обновлении!", ephemeral=True)
    
    # ---------------------------- Команды ----------------------------
    
    @commands.command(name="addmoney")
    async def add_money(self, ctx: commands.Context, user: discord.User, amount: int, currency: str = "wallet"):
        """Добавить деньги пользователю (админ)"""
        if amount <= 0:
            return await ctx.send("❌ Сумма должна быть положительной!")
            
        economy_cog = self.bot.get_cog("EconomyCog")
        if not economy_cog:
            return await ctx.send("❌ Экономическая система не загружена!")
            
        await economy_cog.refresh_account(user.id)
        account = await economy_cog.get_account(user.id)
        
        if currency.lower() == "donate":
            account["donate"] += amount
            target = "донат валюту"
            emoji = "💎"
        else:
            account["wallet"] += amount
            target = "игровую валюту"
            emoji = "💰"
            
        await economy_cog.save_account(user.id)
        
        embed = discord.Embed(
            title="🛠 Административная команда",
            description=f"Добавлено {amount} {target} {emoji} пользователю {user.display_name}",
            color=discord.Color.blue()
        )
        await ctx.send(embed=embed)
    
    @commands.command(name="removemoney")
    async def remove_money(self, ctx: commands.Context, user: discord.User, amount: int, currency: str = "wallet"):
        """Удалить деньги у пользователя (админ)"""
        if amount <= 0:
            return await ctx.send("❌ Сумма должна быть положительной!")
            
        economy_cog = self.bot.get_cog("EconomyCog")
        if not economy_cog:
            return await ctx.send("❌ Экономическая система не загружена!")
            
        account = await economy_cog.get_account(user.id)
        
        if currency.lower() == "donate":
            if account["donate"] < amount:
                return await ctx.send("❌ У пользователя недостаточно донат валюты!")
            account["donate"] -= amount
            target = "донат валюты"
            emoji = "💎"
        else:
            if account["wallet"] < amount:
                return await ctx.send("❌ У пользователя недостаточно игровой валюты!")
            account["wallet"] -= amount
            target = "игровой валюты"
            emoji = "💰"
            
        await economy_cog.save_account(user.id)
        
        embed = discord.Embed(
            title="🛠 Административная команда",
            description=f"Удалено {amount} {target} {emoji} у пользователя {user.display_name}",
            color=discord.Color.blue()
        )
        await ctx.send(embed=embed)
    
    @commands.command(name="resetmoney")
    async def reset_money(self, ctx: commands.Context, user: discord.User):
        """Сбросить баланс пользователя (админ)"""
        economy_cog = self.bot.get_cog("EconomyCog")
        if not economy_cog:
            return await ctx.send("❌ Экономическая система не загружена!")
            
        account = await economy_cog.get_account(user.id)
        account["wallet"] = 0
        account["donate"] = 0
        
        await economy_cog.save_account(user.id)
        
        embed = discord.Embed(
            title="🛠 Административная команда",
            description=f"Баланс пользователя {user.display_name} сброшен!",
            color=discord.Color.blue()
        )
        await ctx.send(embed=embed)
    
    @commands.command(name="setmoney")
    async def set_money(self, ctx: commands.Context, user: discord.User, wallet: int, donate: int):
        """Установить баланс пользователя (админ)"""
        if wallet < 0 or donate < 0:
            return await ctx.send("❌ Баланс не может быть отрицательным!")
            
        economy_cog = self.bot.get_cog("EconomyCog")
        if not economy_cog:
            return await ctx.send("❌ Экономическая система не загружена!")
            
        account = await economy_cog.get_account(user.id)
        account["wallet"] = wallet
        account["donate"] = donate
        
        await economy_cog.save_account(user.id)
        
        embed = discord.Embed(
            title="🛠 Административная команда",
            description=f"Баланс пользователя {user.display_name} установлен:\nИгровая валюта: {wallet} монет\nДонат валюта: {donate} 💎",
            color=discord.Color.blue()
        )
        await ctx.send(embed=embed)
    
    @commands.command(name="economystats")
    async def economy_stats(self, ctx: commands.Context):
        """Статистика экономики сервера"""
        economy_cog = self.bot.get_cog("EconomyCog")
        if not economy_cog:
            return await ctx.send("❌ Экономическая система не загружена!")
            
        # Получаем статистику
        total_wallet = 0
        total_donate = 0
        active_users = 0
        richest = None
        max_balance = 0
        
        for member in ctx.guild.members:
            if not member.bot:
                account = await economy_cog.get_account(member.id)
                total_wallet += account["wallet"]
                total_donate += account["donate"]
                active_users += 1
                
                if account["wallet"] + account["donate"] > max_balance:
                    max_balance = account["wallet"] + account["donate"]
                    richest = member
        
        avg_wallet = total_wallet // active_users if active_users else 0
        avg_donate = total_donate // active_users if active_users else 0
        
        embed = discord.Embed(
            title="📊 Статистика экономики сервера",
            color=discord.Color.blue()
        )
        embed.add_field(name="Участников", value=str(active_users), inline=True)
        embed.add_field(name="Общая игровая валюта", value=f"{total_wallet} монет", inline=True)
        embed.add_field(name="Общая донат валюта", value=f"{total_donate} 💎", inline=True)
        embed.add_field(name="Средний баланс", value=f"{avg_wallet} монет + {avg_donate} 💎", inline=True)
        
        if richest:
            account = await economy_cog.get_account(richest.id)
            embed.add_field(
                name="Самый богатый участник", 
                value=f"{richest.display_name}\n{account['wallet']} монет + {account['donate']} 💎",
                inline=False
            )
        
        await ctx.send(embed=embed)

async def setup(bot: commands.Bot) -> None:
    """Настройка кога"""
    await bot.add_cog(AdminCog(bot))