"""
드론 아이콘 파비콘 생성 스크립트
웹 페이지의 SVG 드론 아이콘과 동일한 디자인
"""

from PIL import Image, ImageDraw

def create_drone_favicon():
    # 64x64 이미지 생성 (투명 배경)
    img = Image.new('RGBA', (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # 색상 정의 (웹 SVG와 동일)
    orange = (255, 165, 0, 255)       # #FFA500 - 드론 암
    dark_orange = (255, 140, 0, 255)  # #FF8C00 - 드론 본체
    orange_stroke = (230, 103, 0, 255) # #E67300 - 본체 테두리
    dark_gray = (51, 51, 51, 255)     # #333 - 프로펠러
    gray = (102, 102, 102, 255)       # #666 - 카메라

    # 중심점
    cx, cy = 32, 32

    # ===== 드론 암 (X자 형태) =====
    # 대각선 암 그리기 (좌상-우하)
    draw.line([(12, 12), (52, 52)], fill=orange, width=4)
    # 대각선 암 그리기 (우상-좌하)
    draw.line([(52, 12), (12, 52)], fill=orange, width=4)

    # ===== 4개의 프로펠러 (모서리에 위치) =====
    propeller_positions = [
        (12, 12),   # 좌상
        (52, 12),   # 우상
        (12, 52),   # 좌하
        (52, 52),   # 우하
    ]

    for px, py in propeller_positions:
        # 프로펠러 원 (검정 테두리만)
        prop_r = 10
        draw.ellipse(
            [px - prop_r, py - prop_r, px + prop_r, py + prop_r],
            fill=None,
            outline=dark_gray,
            width=3
        )

    # ===== 드론 본체 (중앙 원) =====
    body_radius = 10
    # 본체 채우기
    draw.ellipse(
        [cx - body_radius, cy - body_radius, cx + body_radius, cy + body_radius],
        fill=dark_orange,
        outline=orange_stroke,
        width=2
    )

    # ===== 본체 중앙 카메라 (작은 원) =====
    cam_r = 4
    draw.ellipse(
        [cx - cam_r, cy - cam_r, cx + cam_r, cy + cam_r],
        fill=gray
    )

    # ICO 파일로 저장
    img.save('static/favicon.ico', format='ICO', sizes=[(64, 64)])
    print("파비콘 생성 완료: static/favicon.ico")

    # PNG로도 저장 (웹 호환성)
    img.save('static/favicon.png', format='PNG')
    print("PNG 버전 생성 완료: static/favicon.png")

if __name__ == "__main__":
    create_drone_favicon()
