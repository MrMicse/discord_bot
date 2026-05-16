# commands/shop.py
import discord
from discord.ext import commands
from discord.ui import Button, View, Select
from typing import Optional
import logging

class ShopView(View):
    """Интерактивное меню магазина"""
    
    def __init__(self, bot: commands.Bot, timeout=180):
        super().__init__(timeout=timeout)
        self.bot = bot
        self.logger = logging.getLogger(__name__)
        
        # Кнопка обмена валюты
        self.add_item(Button(
            style=discord.ButtonStyle.blurple, 
            label="Обмен валюты 💎➡💰", 
            custom_id="exchange_currency"
        ))
        
        # Кнопка будущих функций
        self.add_item(Button(
            style=discord.ButtonStyle.grey, 
            label="Скоро появится...", 
            custom_id="coming_soon",
            disabled=True
        ))
    
    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        """Проверка что взаимодействие от автора команды"""
        return True
    
    async def on_timeout(self):
        """Очистка при таймауте"""
        for item in self.children:
            item.disabled = True
        try:
            await self.message.edit(view=self)
        except:
            pass

class ExchangeModal(discord.ui.Modal):
    """Модальное окно для обмена валюты"""
    
    def __init__(self, bot: commands.Bot):
        super().__init__(title="Обмен донат валюты")
        self.bot = bot
        self.logger = logging.getLogger(__name__)
        
        self.add_item(discord.ui.TextInput(
            label="Сколько 💎 обменять?",
            placeholder="Введите количество",
            min_length=1,
            max_length=10
        ))
    
    async def on_submit(self, interaction: discord.Interaction):
        try:
            amount = int(self.children[0].value)
            if amount <= 0:
                return await interaction.response.send_message(
                    "❌ Количество должно быть положительным!",
                    ephemeral=True
                )
                
            economy_cog = self.bot.get_cog("EconomyCog")
            if not economy_cog:
                return await interaction.response.send_message(
                    "❌ Экономическая система не загружена!",
                    ephemeral=True
                )
                
            account = await economy_cog.get_account(interaction.user.id)
            
            if account["donate"] < amount:
                return await interaction.response.send_message(
                    f"❌ У вас недостаточно донат валюты! Ваш баланс: {account['donate']} 💎",
                    ephemeral=True
                )
            
            # Курс обмена: 1 💎 = 100 монет
            exchange_rate = 100
            exchanged_amount = amount * exchange_rate
            
            account["donate"] -= amount
            account["wallet"] += exchanged_amount
            await economy_cog.save_account(interaction.user.id)
            
            embed = discord.Embed(
                title="✅ Обмен выполнен",
                description=(
                    f"Вы обменяли {amount} 💎 на {exchanged_amount} монет\n"
                    f"Новый баланс: {account['wallet']} монет | {account['donate']} 💎"
                ),
                color=discord.Color.green()
            )
            await interaction.response.send_message(embed=embed, ephemeral=True)
            
        except ValueError:
            await interaction.response.send_message(
                "❌ Пожалуйста, введите корректное число!",
                ephemeral=True
            )
        except Exception as e:
            self.logger.error(f"Ошибка при обмене валюты: {e}")
            await interaction.response.send_message(
                "❌ Произошла ошибка при обмене!",
                ephemeral=True
            )

class ShopCog(commands.Cog):
    """Магазин для покупки ролей и обмена валюты"""
    
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.logger = logging.getLogger(__name__)
        
    @commands.command(name="shop", aliases=["магазин"])
    async def shop(self, ctx: commands.Context):
        """Открывает меню магазина"""
        embed = discord.Embed(
            title="🛒 Магазин сервера",
            description=(
                "Добро пожаловать в магазин сервера!\n"
                "Здесь вы можете обменять донат валюту 💎 на игровую валюту 💰\n\n"
                "**Курс обмена:** 1 💎 = 100 💰"
            ),
            color=discord.Color.gold()
        )
        embed.add_field(
            name="Доступные действия",
            value="• Обмен валюты 💎➡💰\n• Покупка ролей (скоро)\n• Покупка предметов (скоро)",
            inline=False
        )
        
        view = ShopView(self.bot)
        message = await ctx.send(embed=embed, view=view)
        view.message = message
    
    @commands.Cog.listener()
    async def on_interaction(self, interaction: discord.Interaction):
        """Обработчик взаимодействий с кнопками магазина"""
        if not interaction.type == discord.InteractionType.component:
            return
            
        try:
            if interaction.data['custom_id'] == 'exchange_currency':
                # Показываем модальное окно для обмена
                await interaction.response.send_modal(ExchangeModal(self.bot))
                
            elif interaction.data['custom_id'] == 'coming_soon':
                await interaction.response.send_message(
                    "🚧 Эта функция скоро появится!",
                    ephemeral=True
                )
        except Exception as e:
            self.logger.error(f"Ошибка обработки взаимодействия в магазине: {e}")
            await interaction.response.send_message(
                "❌ Произошла ошибка!",
                ephemeral=True
            )

async def setup(bot: commands.Bot) -> None:
    """Настройка кога"""
    await bot.add_cog(ShopCog(bot))