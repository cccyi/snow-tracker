from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from datetime import datetime, timedelta
import os
import uuid

app = Flask(__name__)
basedir = os.path.abspath(os.path.dirname(__file__))
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(basedir, 'weight.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = 'weight-tracker-secret'
db = SQLAlchemy(app)

# 用户模型
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), unique=True, nullable=False)
    reward_per_kg = db.Column(db.Float, nullable=False)  # 每减重1kg获得的金额
    records = db.relationship('WeightRecord', backref='user', lazy=True)

# 体重记录模型
class WeightRecord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    weight = db.Column(db.Float, nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.now)
    note = db.Column(db.String(200))
    batch_id = db.Column(db.String(36))  # 批次ID，用于关联同一次记录的两个用户

# 结算记录模型
class Settlement(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    from_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    to_user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    axue_weight_change = db.Column(db.Float)  # 阿雪体重变化
    shitou_weight_change = db.Column(db.Float)  # 石头体重变化
    timestamp = db.Column(db.DateTime, default=datetime.now)
    from_user = db.relationship('User', foreign_keys=[from_user_id])
    to_user = db.relationship('User', foreign_keys=[to_user_id])

def init_users():
    """初始化用户"""
    if User.query.count() == 0:
        axue = User(name='阿雪', reward_per_kg=200)
        shitou = User(name='石头', reward_per_kg=100)
        db.session.add(axue)
        db.session.add(shitou)
        db.session.commit()

def calculate_settlement(axue_change, shitou_change):
    """
    计算结算金额
    阿雪减重1kg获得200元（石头支付）
    石头减重1kg获得100元（阿雪支付）
    增重为负值，需要反向支付
    """
    # 阿雪的结算：减重为负值（获得钱），增重为正值（付钱）
    axue_amount = -axue_change * 200
    # 石头的结算：减重为负值（获得钱），增重为正值（付钱）
    shitou_amount = -shitou_change * 100

    # 净结算：正数表示阿雪获得钱，负数表示石头获得钱
    net = axue_amount - shitou_amount

    if net > 0:
        # 石头需要给阿雪 net 元
        return ('石头', '阿雪', net)
    elif net < 0:
        # 阿雪需要给石头 |net| 元
        return ('阿雪', '石头', abs(net))
    else:
        return None

@app.route('/', methods=['GET', 'POST'])
def index():
    axue = User.query.filter_by(name='阿雪').first()
    shitou = User.query.filter_by(name='石头').first()

    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'init':
            # 初始化体重
            axue_weight = float(request.form.get('axue_weight'))
            shitou_weight = float(request.form.get('shitou_weight'))
            record_time = request.form.get('record_time')

            # 解析自定义时间
            timestamp = datetime.now()
            if record_time:
                try:
                    timestamp = datetime.strptime(record_time, '%Y-%m-%d')
                except:
                    pass

            if WeightRecord.query.filter_by(user_id=axue.id).count() == 0:
                batch_id = str(uuid.uuid4())
                db.session.add(WeightRecord(user_id=axue.id, weight=axue_weight, note='初始体重', batch_id=batch_id, timestamp=timestamp))
                db.session.add(WeightRecord(user_id=shitou.id, weight=shitou_weight, note='初始体重', batch_id=batch_id, timestamp=timestamp))
                db.session.commit()
                flash('初始体重记录成功！', 'success')

        elif action == 'record':
            # 同时记录两个用户的体重
            axue_weight = request.form.get('axue_weight')
            shitou_weight = request.form.get('shitou_weight')
            note = request.form.get('note', '')
            record_time = request.form.get('record_time')

            # 解析自定义时间
            timestamp = datetime.now()
            if record_time:
                try:
                    timestamp = datetime.strptime(record_time, '%Y-%m-%d')
                except:
                    pass

            # 生成批次ID
            batch_id = str(uuid.uuid4())

            axue_change = None
            shitou_change = None

            # 记录阿雪体重
            if axue_weight:
                axue_weight = float(axue_weight)
                last_axue = WeightRecord.query.filter_by(user_id=axue.id).order_by(WeightRecord.timestamp.desc()).first()
                if last_axue:
                    axue_change = axue_weight - last_axue.weight
                    db.session.add(WeightRecord(user_id=axue.id, weight=axue_weight, note=note, timestamp=timestamp, batch_id=batch_id))

            # 记录石头体重
            if shitou_weight:
                shitou_weight = float(shitou_weight)
                last_shitou = WeightRecord.query.filter_by(user_id=shitou.id).order_by(WeightRecord.timestamp.desc()).first()
                if last_shitou:
                    shitou_change = shitou_weight - last_shitou.weight
                    db.session.add(WeightRecord(user_id=shitou.id, weight=shitou_weight, note=note, timestamp=timestamp, batch_id=batch_id))

            # 计算结算
            if axue_change is not None or shitou_change is not None:
                axue_c = axue_change if axue_change is not None else 0
                shitou_c = shitou_change if shitou_change is not None else 0

                settlement = calculate_settlement(axue_c, shitou_c)
                if settlement:
                    from_name, to_name, amount = settlement
                    from_user = User.query.filter_by(name=from_name).first()
                    to_user = User.query.filter_by(name=to_name).first()

                    settlement_record = Settlement(
                        from_user_id=from_user.id,
                        to_user_id=to_user.id,
                        amount=amount,
                        axue_weight_change=axue_c,
                        shitou_weight_change=shitou_c,
                        timestamp=timestamp
                    )
                    db.session.add(settlement_record)

                db.session.commit()

                # 提示信息
                messages = []
                if axue_change is not None and axue_change != 0:
                    if axue_change < 0:
                        messages.append(f'阿雪减重 {abs(axue_change):.2f}kg')
                    else:
                        messages.append(f'阿雪增重 {axue_change:.2f}kg')
                if shitou_change is not None and shitou_change != 0:
                    if shitou_change < 0:
                        messages.append(f'石头减重 {abs(shitou_change):.2f}kg')
                    else:
                        messages.append(f'石头增重 {shitou_change:.2f}kg')
                if messages:
                    flash('，'.join(messages), 'success' if (axue_change or 0) <= 0 and (shitou_change or 0) <= 0 else 'warning')
            else:
                flash('请至少输入一个用户的体重', 'error')

        return redirect(url_for('index'))

    # 获取数据用于显示
    axue_records = WeightRecord.query.filter_by(user_id=axue.id).order_by(WeightRecord.timestamp.desc()).all() if axue else []
    shitou_records = WeightRecord.query.filter_by(user_id=shitou.id).order_by(WeightRecord.timestamp.desc()).all() if shitou else []
    settlements = Settlement.query.order_by(Settlement.timestamp.desc()).all()

    # 计算累计结算
    # 阿雪：总收入（收到钱）、总支出（付出钱）、净余额
    total_axue_income = sum(s.amount for s in settlements if s.to_user.name == '阿雪')
    total_axue_expense = sum(s.amount for s in settlements if s.from_user.name == '阿雪')
    axue_balance = total_axue_income - total_axue_expense

    # 石头：总收入（收到钱）、总支出（付出钱）、净余额
    total_shitou_income = sum(s.amount for s in settlements if s.to_user.name == '石头')
    total_shitou_expense = sum(s.amount for s in settlements if s.from_user.name == '石头')
    shitou_balance = total_shitou_income - total_shitou_expense

    # 计算累计减重（最新体重 - 初始体重）
    axue_total_change = 0
    shitou_total_change = 0
    if axue_records and len(axue_records) >= 2:
        # records 是按时间倒序，所以第一条是最新的，最后一条是初始
        axue_total_change = axue_records[0].weight - axue_records[-1].weight
    if shitou_records and len(shitou_records) >= 2:
        shitou_total_change = shitou_records[0].weight - shitou_records[-1].weight

    # 计算本次收支（最新体重与上次体重的变化）
    current_settlement = None
    axue_last_change = 0
    shitou_last_change = 0
    if axue_records and len(axue_records) >= 2:
        axue_last_change = axue_records[0].weight - axue_records[1].weight
    if shitou_records and len(shitou_records) >= 2:
        shitou_last_change = shitou_records[0].weight - shitou_records[1].weight

    # 只有当有变化时才计算本次结算
    if axue_last_change != 0 or shitou_last_change != 0:
        current_settlement = calculate_settlement(axue_last_change, shitou_last_change)

    # 计算默认日期：上次记录后一周
    default_date = None
    if axue_records:
        last_date = axue_records[0].timestamp
        default_date = (last_date + timedelta(days=7)).strftime('%Y-%m-%d')

    return render_template('index.html',
                          axue=axue, shitou=shitou,
                          axue_records=axue_records,
                          shitou_records=shitou_records,
                          settlements=settlements,
                          total_axue_income=total_axue_income,
                          total_axue_expense=total_axue_expense,
                          axue_balance=axue_balance,
                          total_shitou_income=total_shitou_income,
                          total_shitou_expense=total_shitou_expense,
                          shitou_balance=shitou_balance,
                          axue_total_change=axue_total_change,
                          shitou_total_change=shitou_total_change,
                          current_settlement=current_settlement,
                          axue_last_change=axue_last_change,
                          shitou_last_change=shitou_last_change,
                          default_date=default_date,
                          initialized=len(axue_records) > 0)

@app.route('/edit/<int:record_id>', methods=['POST'])
def edit_record(record_id):
    """编辑体重记录"""
    record = WeightRecord.query.get_or_404(record_id)
    record.weight = float(request.form.get('weight'))
    record.note = request.form.get('note', '')
    record_time = request.form.get('record_time')

    if record_time:
        try:
            new_timestamp = datetime.strptime(record_time, '%Y-%m-%d')
            record.timestamp = new_timestamp
            # 同时更新同批次其他记录的时间
            if record.batch_id:
                other_records = WeightRecord.query.filter(
                    WeightRecord.batch_id == record.batch_id,
                    WeightRecord.id != record.id
                ).all()
                for r in other_records:
                    r.timestamp = new_timestamp
        except:
            pass
    db.session.commit()
    flash('记录已更新', 'success')
    return redirect(url_for('index'))

@app.route('/delete/<int:record_id>', methods=['POST'])
def delete_record(record_id):
    """删除体重记录"""
    record = WeightRecord.query.get_or_404(record_id)
    db.session.delete(record)
    db.session.commit()
    flash('记录已删除', 'success')
    return redirect(url_for('index'))

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        init_users()
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)