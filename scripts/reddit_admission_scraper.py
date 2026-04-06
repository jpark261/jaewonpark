"""
Reddit Fall 2026 Admission Stats Scraper
=========================================
대상 서브레딧: r/ApplyingToCollege, r/chanceme, r/TransferStudents
수집 데이터: 대학교, GPA, SAT/ACT, EC, 합/불 결과, 한마디 인용
"""

import praw
import re
import json
import csv
from datetime import datetime

# ─────────────────────────────────────────
# 1. Reddit API 인증 (여기에 입력하세요)
# ─────────────────────────────────────────
CLIENT_ID     = "YOUR_CLIENT_ID"
CLIENT_SECRET = "YOUR_CLIENT_SECRET"
USER_AGENT    = "python:admission_stats_scraper:v1.0 (by /u/YOUR_REDDIT_USERNAME)"

# ─────────────────────────────────────────
# 2. 수집 설정
# ─────────────────────────────────────────
TARGET_SUBREDDITS = ["ApplyingToCollege", "chanceme", "TransferStudents"]

SEARCH_QUERIES = [
    "accepted 2026 stats GPA SAT",
    "I got in class of 2030 stats",
    "results 2026 GPA SAT EC",
    "admitted fall 2026 stats",
    "got accepted stats GPA",
]

TOP_UNIVERSITIES = [
    "Harvard", "MIT", "Stanford", "Yale", "Princeton", "Columbia",
    "UPenn", "Brown", "Dartmouth", "Cornell", "Duke", "Northwestern",
    "UChicago", "Johns Hopkins", "Caltech", "Vanderbilt", "Rice",
    "Notre Dame", "Georgetown", "Carnegie Mellon", "UCLA", "UC Berkeley",
]

# ─────────────────────────────────────────
# 3. 파서 함수
# ─────────────────────────────────────────

def extract_gpa(text):
    """GPA 파싱: 4.0/4.0, 3.9 UW, 4.5 W, 4.0 out of 4.0 등"""
    patterns = [
        r'GPA[:\s]*([0-9.]+)\s*/\s*([0-9.]+)',         # 4.0/4.0
        r'GPA[:\s]*([0-9.]+)\s*\(?(unweighted|UW)\)?', # 3.9 UW
        r'GPA[:\s]*([0-9.]+)\s*\(?(weighted|W)\)?',    # 4.5 W
        r'([0-9.]+)\s*out of\s*([0-9.]+)\s*(?:UW|unweighted)?',
        r'UW(?:GPA)?[:\s]*([0-9.]+)',
        r'W(?:GPA)?[:\s]*([0-9.]+)',
    ]
    results = {}
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            if 'unweighted' in pat.lower() or 'UW' in pat:
                results['gpa_uw'] = m.group(1)
            elif 'weighted' in pat.lower() or '/W' in pat or ' W' in pat:
                results['gpa_w'] = m.group(1)
            elif len(m.groups()) >= 2:
                results['gpa_uw'] = m.group(1)
                results['gpa_scale'] = m.group(2)
    return results if results else None


def extract_sat(text):
    """SAT 파싱: SAT: 1560, 800M, 760 EBRW 등"""
    patterns = [
        r'SAT[:\s]*([0-9]{4})',                          # SAT: 1560
        r'SAT[:\s]*([0-9]{3,4})\s*(?:/\s*1600)?',
        r'([0-9]{4})\s*SAT',
        r'SAT\s+(?:score)?[:\s]*([0-9]{4})',
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            score = int(m.group(1))
            if 400 <= score <= 1600:
                return score
    return None


def extract_act(text):
    """ACT 파싱"""
    patterns = [
        r'ACT[:\s]*([0-9]{2})',
        r'([0-9]{2})\s*ACT',
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            score = int(m.group(1))
            if 1 <= score <= 36:
                return score
    return None


def extract_university(text):
    """합격 대학 파싱"""
    found = []
    for uni in TOP_UNIVERSITIES:
        if re.search(rf'\b{re.escape(uni)}\b', text, re.IGNORECASE):
            found.append(uni)
    return found if found else None


def extract_result(text):
    """합불 결과 파싱"""
    text_lower = text.lower()
    if any(w in text_lower for w in ['accepted', 'admitted', 'got in', 'i got in', "i'm in", 'acceptance']):
        return 'Accepted'
    elif any(w in text_lower for w in ['rejected', 'denied', 'waitlisted', 'deferred']):
        if 'waitlist' in text_lower:
            return 'Waitlisted'
        elif 'defer' in text_lower:
            return 'Deferred'
        return 'Rejected'
    return None


def extract_ec(text):
    """주요 EC 키워드 파싱"""
    ec_keywords = [
        'president', 'captain', 'founder', 'co-founder', 'published', 'research',
        'olympiad', 'competition', 'award', 'intern', 'volunteer', 'NHS',
        'student government', 'debate', 'orchestra', 'varsity', 'club',
        'USAMO', 'USAJMO', 'USACO', 'AMC', 'AIME', 'science olympiad',
        'national merit', 'NMSF', 'AP scholar', 'valedictorian', 'salutatorian',
    ]
    found = []
    for kw in ec_keywords:
        if kw.lower() in text.lower():
            # 해당 키워드 주변 문장 추출
            idx = text.lower().find(kw.lower())
            snippet = text[max(0, idx-20):idx+60].replace('\n', ' ').strip()
            found.append(snippet)
    return found[:5] if found else None  # 최대 5개


def extract_notable_quote(text, max_len=200):
    """인상적인 한 문장 추출 (합격 감정 표현)"""
    quote_patterns = [
        r'(I (can\'t|cannot) believe[^.!?]*[.!?])',
        r'(I (was|am) so (excited|happy|shocked|surprised|ecstatic)[^.!?]*[.!?])',
        r'(I (cried|screamed|jumped)[^.!?]*[.!?])',
        r'(dream (school|college|university)[^.!?]*[.!?])',
        r'(never (thought|expected)[^.!?]*[.!?])',
        r'(worked (so hard|hard)[^.!?]*[.!?])',
    ]
    for pat in quote_patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            return m.group(1)[:max_len]
    return None


def parse_post(post):
    """게시글 전체 파싱 → structured dict"""
    full_text = (post.title or '') + '\n' + (post.selftext or '')

    result = {
        'post_id': post.id,
        'title': post.title,
        'url': f"https://reddit.com{post.permalink}",
        'subreddit': str(post.subreddit),
        'created': datetime.fromtimestamp(post.created_utc).strftime('%Y-%m-%d'),
        'score': post.score,
        'universities': extract_university(full_text),
        'result': extract_result(full_text),
        'sat': extract_sat(full_text),
        'act': extract_act(full_text),
        'gpa': extract_gpa(full_text),
        'ec': extract_ec(full_text),
        'notable_quote': extract_notable_quote(full_text),
        'comments_data': []
    }

    # 댓글에서 stat 추가 추출 (stat 공유는 주로 댓글)
    try:
        post.comments.replace_more(limit=0)
        for comment in post.comments.list()[:20]:
            body = comment.body if hasattr(comment, 'body') else ''
            if any(kw in body.lower() for kw in ['gpa', 'sat', 'act', 'accepted', 'admitted']):
                comment_data = {
                    'text_snippet': body[:300],
                    'sat': extract_sat(body),
                    'act': extract_act(body),
                    'gpa': extract_gpa(body),
                    'result': extract_result(body),
                    'universities': extract_university(body),
                    'ec': extract_ec(body),
                    'quote': extract_notable_quote(body),
                }
                # 의미있는 데이터가 있을 때만 저장
                if comment_data['sat'] or comment_data['gpa']:
                    result['comments_data'].append(comment_data)
    except Exception as e:
        pass

    return result


# ─────────────────────────────────────────
# 4. 메인 실행
# ─────────────────────────────────────────

def run_scraper(limit_per_query=25, output_file='admission_stats_2026.json'):
    reddit = praw.Reddit(
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        user_agent=USER_AGENT,
    )

    all_results = []
    seen_ids = set()

    for subreddit_name in TARGET_SUBREDDITS:
        subreddit = reddit.subreddit(subreddit_name)
        print(f"\n🔍 Scraping r/{subreddit_name}...")

        for query in SEARCH_QUERIES:
            print(f"  Query: '{query}'")
            try:
                posts = subreddit.search(query, sort='new', time_filter='year', limit=limit_per_query)
                for post in posts:
                    if post.id in seen_ids:
                        continue
                    seen_ids.add(post.id)

                    parsed = parse_post(post)

                    # 필터: 대학교 정보 or SAT/GPA 있는 것만
                    if parsed['universities'] or parsed['sat'] or parsed['gpa']:
                        all_results.append(parsed)
                        uni_str = ', '.join(parsed['universities']) if parsed['universities'] else 'Unknown'
                        print(f"    ✅ [{parsed['result'] or '?'}] {uni_str} | SAT: {parsed['sat']} | GPA: {parsed['gpa']}")

            except Exception as e:
                print(f"    ⚠️ Error: {e}")

    # JSON 저장
    with open(output_file, 'w', encoding='utf-8') as f:
        json.dump(all_results, f, ensure_ascii=False, indent=2, default=str)

    # CSV 저장 (카드뉴스용 간단 버전)
    csv_file = output_file.replace('.json', '.csv')
    with open(csv_file, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.writer(f)
        writer.writerow(['대학교', '결과', 'SAT', 'ACT', 'GPA(UW)', 'GPA(W)', 'EC 요약', '한마디', '링크', '날짜'])
        for r in all_results:
            uni = ', '.join(r['universities']) if r['universities'] else ''
            gpa_uw = r['gpa'].get('gpa_uw', '') if r['gpa'] else ''
            gpa_w  = r['gpa'].get('gpa_w', '')  if r['gpa'] else ''
            ec_summary = ' | '.join(r['ec'][:2]) if r['ec'] else ''
            writer.writerow([
                uni, r['result'], r['sat'], r['act'],
                gpa_uw, gpa_w, ec_summary, r['notable_quote'], r['url'], r['created']
            ])

    print(f"\n✅ 완료! {len(all_results)}개 수집")
    print(f"   → {output_file}")
    print(f"   → {csv_file}")
    return all_results


if __name__ == "__main__":
    results = run_scraper(limit_per_query=50, output_file='/home/user/jaewonpark/scripts/admission_stats_2026.json')
