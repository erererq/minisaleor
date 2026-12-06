class Solution:
    def hIndex(self, citations: list[int]) -> int:
        n=len(citations)
        right=n
        left=0
        def check(candidate):
            return citations[n-candidate]>=candidate
        while left<=right:
            mid=(left+right)//2
            if check(mid):
                left=mid+1
            else:
                right=mid-1
        return left


a = Solution()
print(a.hIndex([0,1,3,5,6]))
